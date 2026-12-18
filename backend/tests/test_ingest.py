"""Integration test of the ingestion loop: real Postgres + recorded real transactions served by a
fake RPC transport (pagination, chain head, transient failures).

Needs TEST_DATABASE_URL (a disposable database), e.g.
  postgresql+psycopg://tracker@localhost:5433/tracker_test
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, select, text

from tests.conftest import load_fixture
from tracker.ingest import Ingester
from tracker.models import Base, IngestCursor, PaymentRow
from tracker.rpc import HttpTransport, RpcError, StellarRpc
from tracker.store import seed_registry

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL not set")


class FakeChain:
    """Serves getHealth/getTransactions over an in-memory ledger range."""

    def __init__(self, records: list[dict[str, Any]], oldest: int, latest: int) -> None:
        self.records = sorted(records, key=lambda r: (int(r["ledger"]), r["txHash"]))
        self.oldest, self.latest = oldest, latest
        self.fail_next = 0
        self.calls: list[str] = []

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append(method)
        if self.fail_next:
            self.fail_next -= 1
            raise httpx.ConnectError("simulated outage")
        p = params or {}
        if method == "getHealth":
            return {"status": "healthy", "oldestLedger": self.oldest, "latestLedger": self.latest}
        if method == "getTransactions":
            limit = p["pagination"]["limit"]
            if "cursor" in p["pagination"]:
                start_idx = int(p["pagination"]["cursor"])
            else:
                start = p["startLedger"]
                if start > self.latest or start < self.oldest:
                    raise RpcError(
                        -32600,
                        f"startLedger must be between the oldest ledger: {self.oldest} "
                        f"and the latest ledger: {self.latest}",
                    )
                start_idx = next(
                    (i for i, r in enumerate(self.records) if int(r["ledger"]) >= start), len(self.records)
                )
            visible = [r for r in self.records if int(r["ledger"]) <= self.latest]
            page = visible[start_idx : start_idx + limit]
            return {"transactions": page, "latestLedger": self.latest, "cursor": str(start_idx + len(page))}
        raise AssertionError(f"unexpected method {method}")


def _records() -> list[dict[str, Any]]:
    names = [
        "x402_testnet_feebump_v1",
        "x402_testnet_feebump_v2creds",
        "sponsored_unknown_testnet",
        "self_transfer_testnet",
        "dex_replace_batch_testnet",
    ]
    return [load_fixture(n)["record"] for n in names]


@pytest.fixture
def engine() -> Any:
    assert DB_URL
    eng = create_engine(DB_URL)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    with eng.begin() as c:
        from sqlalchemy.orm import Session

        with Session(bind=c) as s:
            seed_registry(s)
            s.commit()
    yield eng
    eng.dispose()


def _ingester(chain: FakeChain, engine: Any, start: int, limit: int = 2) -> Ingester:
    return Ingester(
        StellarRpc(chain),
        engine,
        "testnet",
        start_ledger=start,
        page_limit=limit,
        wasm_lookup=lambda _c: None,
        token_lookup=lambda _c: ("TOK", 7),
    )


def _drain(ing: Ingester, max_steps: int = 50) -> None:
    for _ in range(max_steps):
        if ing.step().caught_up:
            return
    raise AssertionError("did not catch up")


def test_backfill_paginates_classifies_and_sets_cursor(engine: Any) -> None:
    recs = _records()
    ledgers = [int(r["ledger"]) for r in recs]
    chain = FakeChain(recs, oldest=min(ledgers) - 10, latest=max(ledgers) + 5)
    _drain(_ingester(chain, engine, start=min(ledgers)))

    with engine.connect() as c:
        rows = c.execute(select(PaymentRow.tx_hash, PaymentRow.protocol, PaymentRow.asset_code)).all()
        cur = c.execute(select(IngestCursor.last_ledger)).scalar_one()
    by_hash = {h: (p, a) for h, p, a in rows}
    assert by_hash[recs[0]["txHash"]] == ("x402", "USDC")  # known token from seed
    assert by_hash[recs[1]["txHash"]][0] == "x402"
    assert by_hash[recs[2]["txHash"]][0] == "unknown"
    assert len(rows) == 3  # self transfer + DEX trade ignored
    assert cur == chain.latest


def test_rerun_is_idempotent_and_resumes_from_cursor(engine: Any) -> None:
    recs = _records()
    ledgers = [int(r["ledger"]) for r in recs]
    chain = FakeChain(recs, oldest=min(ledgers) - 10, latest=max(ledgers) + 5)
    _drain(_ingester(chain, engine, start=min(ledgers)))
    # Fresh process with an absurd start ledger: must resume from the DB cursor, not reprocess.
    ing2 = _ingester(chain, engine, start=1)
    assert ing2.resolve_start() == chain.latest + 1
    r = ing2.step()  # ahead of head -> caught up, no error
    assert r.caught_up and r.txs == 0
    # Even a forced full re-ingest must not duplicate rows.
    with engine.begin() as c:
        c.execute(text("DELETE FROM ingest_cursor"))
    _drain(_ingester(chain, engine, start=min(ledgers)))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 3


def test_follows_new_ledgers(engine: Any) -> None:
    recs = _records()
    ledgers = sorted(int(r["ledger"]) for r in recs)
    chain = FakeChain(recs, oldest=ledgers[0] - 10, latest=ledgers[0])  # head before most txs exist
    ing = _ingester(chain, engine, start=ledgers[0] - 1)
    _drain(ing)
    with engine.connect() as c:
        first = c.execute(text("SELECT count(*) FROM payments")).scalar_one()
    chain.latest = ledgers[-1] + 1  # chain advances
    _drain(ing)
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 3 > first


def test_start_older_than_retention_is_clamped(engine: Any) -> None:
    recs = _records()
    ledgers = [int(r["ledger"]) for r in recs]
    chain = FakeChain(recs, oldest=min(ledgers), latest=max(ledgers))
    assert _ingester(chain, engine, start=5).resolve_start() == min(ledgers)


def test_http_transport_retries_transient_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"sequence": 42}})

    t = HttpTransport("http://rpc.invalid", max_retries=5, base_delay=0.001)
    t.client = httpx.Client(transport=httpx.MockTransport(handler))
    assert StellarRpc(t).latest_ledger() == 42
    assert calls["n"] == 3


def test_run_loop_survives_outage(engine: Any) -> None:
    recs = _records()
    ledgers = [int(r["ledger"]) for r in recs]
    chain = FakeChain(recs, oldest=min(ledgers) - 10, latest=max(ledgers) + 5)
    chain.fail_next = 2  # first two RPC calls blow up
    ing = _ingester(chain, engine, start=min(ledgers))
    steps = {"n": 0}

    def stop() -> bool:
        steps["n"] += 1
        return steps["n"] > 15

    import tracker.ingest as mod

    orig_sleep = mod.time.sleep
    mod.time.sleep = lambda _s: None  # type: ignore[assignment]
    try:
        ing.run_forever(poll_interval_s=0, stop=stop)
    finally:
        mod.time.sleep = orig_sleep  # type: ignore[assignment]
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 3


def test_parallel_backfill_matches_sequential(engine: Any) -> None:
    recs = _records()
    ledgers = sorted(int(r["ledger"]) for r in recs)
    chain = FakeChain(recs, oldest=ledgers[0] - 10, latest=ledgers[-1] + 5)
    ing = _ingester(chain, engine, start=ledgers[0] - 10, limit=1)
    span = chain.latest - (ledgers[0] - 10)
    ing.backfill(workers=3, chunk=max(1, span // 7))
    with engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payments")).scalar_one() == 3
        assert c.execute(select(IngestCursor.last_ledger)).scalar_one() == chain.latest
    # Follow mode continues seamlessly from the backfill cursor.
    r = ing.step()
    assert r.caught_up and r.txs == 0
