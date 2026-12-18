"""API tests: real Postgres, real recorded transactions loaded through POST /index/tx (served by a
fake RPC), then every read endpoint checked against what those transactions contain.

Needs TEST_DATABASE_URL (a disposable database), like test_ingest.py.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import load_fixture
from tracker.api import main as api
from tracker.models import Base
from tracker.rpc import StellarRpc
from tracker.store import seed_registry

DB_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="TEST_DATABASE_URL not set")

TOKEN = "test-admin-token"
FIXTURES = [
    "x402_testnet_feebump_v1",  # x402, 0.01 USDC to the stellar.org demo merchant
    "x402_testnet_feebump_v2creds",  # x402, ADDRESS_V2 credentials
    "mpp_charge_sponsored_testnet",  # MPP once the sample fee payer is registered
    "mpp_charge_push_testnet",  # MPP once the sample merchant is registered
    "sponsored_unknown_testnet",  # sponsored shape, unknown submitter -> "unknown"
    "self_transfer_testnet",  # not a payment
]
MISSING = "ab" * 32
SAMPLE_FEE_PAYER = "GACSYQ7WAGQNOVCEA36LW3WGRI3B7IBLREBB4T3CHTHYMAWNVOYNPVVH"
SAMPLE_MERCHANT = "GDZ6HB7S4N3QJXCFYT2U2EIG275IZUHMSBLDCEPLWJ35UO4KMRIXO6WB"


class FakeRpc:
    """getTransaction from fixtures; no contract instances, no token simulation."""

    def __init__(self) -> None:
        self.txs = {}
        for name in FIXTURES:
            rec = load_fixture(name)["record"]
            self.txs[rec["txHash"]] = rec

    def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        p = params or {}
        if method == "getTransaction":
            return self.txs.get(p["hash"], {"status": "NOT_FOUND"})
        if method == "getLedgerEntries":
            return {"entries": []}
        raise AssertionError(f"unexpected RPC {method}")


def _hash(name: str) -> str:
    return str(load_fixture(name)["record"]["txHash"])


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    assert DB_URL
    engine = create_engine(DB_URL)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as s:
        seed_registry(s)
        s.commit()

    def db() -> Iterator[Session]:
        with factory() as s:
            yield s

    rpc = StellarRpc(FakeRpc())
    monkeypatch.setattr(api.settings, "admin_token", TOKEN)
    api.app.dependency_overrides[api.get_db] = db
    api.app.dependency_overrides[api.get_rpc_factory] = lambda: lambda _network: rpc
    yield TestClient(api.app)  # no `with`: skip the startup hook, which uses DATABASE_URL
    api.app.dependency_overrides.clear()
    engine.dispose()


def _admin(client: TestClient, path: str, body: dict[str, Any], token: str | None = TOKEN) -> Any:
    headers = {"x-admin-token": token} if token else {}
    return client.post(path, json=body, headers=headers)


def _register_samples(client: TestClient) -> None:
    for address, role in ((SAMPLE_FEE_PAYER, "facilitator"), (SAMPLE_MERCHANT, "mpp_server")):
        r = _admin(
            client,
            "/registry",
            {"network": "testnet", "address": address, "role": role, "protocol": "mpp", "label": role},
        )
        assert r.status_code == 200, r.text


def _index_all(client: TestClient) -> dict[str, str]:
    hashes = [_hash(n) for n in FIXTURES] + [MISSING]
    r = _admin(client, "/index/tx", {"network": "testnet", "tx_hashes": hashes})
    assert r.status_code == 200, r.text
    return {x["tx_hash"]: x["status"] for x in r.json()["results"]}


def test_admin_endpoints_require_token(client: TestClient) -> None:
    body = {"network": "testnet", "tx_hashes": [MISSING]}
    assert _admin(client, "/index/tx", body, token=None).status_code == 401
    assert _admin(client, "/index/tx", body, token="wrong").status_code == 401
    assert _admin(client, "/index/tx", {"network": "testnet", "tx_hashes": ["xyz"]}).status_code == 422


def test_index_tx_statuses_and_idempotency(client: TestClient) -> None:
    _register_samples(client)
    status = _index_all(client)
    assert status[_hash("x402_testnet_feebump_v1")] == "indexed"
    assert status[_hash("mpp_charge_push_testnet")] == "indexed"
    assert status[_hash("self_transfer_testnet")] == "not_a_payment"
    assert status[MISSING] == "not_found"
    again = _index_all(client)
    assert again[_hash("x402_testnet_feebump_v1")] == "already_indexed"


def test_stats_and_leaderboards(client: TestClient) -> None:
    _register_samples(client)
    _index_all(client)

    ov = client.get("/stats/overview", params={"network": "testnet"}).json()
    assert ov["payments"] == 5
    assert ov["by_protocol"] == {"x402": 2, "mpp": 2, "unknown": 1}

    only_mpp = client.get("/stats/overview", params={"network": "testnet", "protocol": "mpp"}).json()
    assert only_mpp["payments"] == 2
    assert client.get("/stats/overview", params={"network": "mainnet"}).json()["payments"] == 0

    ts = client.get("/stats/timeseries", params={"network": "testnet", "interval": "hour"}).json()
    assert sum(b["count"] for b in ts["buckets"]) == 5
    assert all(sum(b["by_protocol"].values()) == b["count"] for b in ts["buckets"])

    merchants = client.get("/merchants/top", params={"network": "testnet", "order_by": "count"}).json()
    assert merchants["total"] >= 2 and len(merchants["items"]) == merchants["total"]
    mpp_merchant = next(m for m in merchants["items"] if m["address"] == SAMPLE_MERCHANT)
    assert mpp_merchant["count"] == 2 and mpp_merchant["protocols"] == ["mpp"]
    assert mpp_merchant["label"] == "mpp_server"

    paged = client.get("/payers/top", params={"network": "testnet", "limit": 1, "offset": 0}).json()
    assert len(paged["items"]) == 1 and paged["total"] >= 2

    assets = {a["asset_code"]: a for a in client.get("/assets/breakdown").json()}
    assert "USDC" in assets and "XLM" in assets


def test_recent_payments_keyset_pagination(client: TestClient) -> None:
    _register_samples(client)
    _index_all(client)
    seen: list[int] = []
    cursor = None
    while True:
        params: dict[str, Any] = {"network": "testnet", "limit": 2}
        if cursor:
            params["before"] = cursor
        page = client.get("/payments/recent", params=params).json()
        seen += [p["id"] for p in page["items"]]
        for p in page["items"]:
            assert p["explorer_url"].endswith(p["tx_hash"])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 5
    assert client.get("/payments/recent", params={"before": "nonsense"}).status_code == 422


def test_registering_a_facilitator_relabels_existing_payments(client: TestClient) -> None:
    _index_all(client)  # sample accounts not registered yet
    before = client.get("/stats/overview", params={"network": "testnet"}).json()["by_protocol"]
    assert before.get("mpp", 0) == 0  # push tx is not a payment without the merchant; sponsored is unknown
    _register_samples(client)
    after = client.get("/stats/overview", params={"network": "testnet"}).json()["by_protocol"]
    assert after["mpp"] == 1  # the stored sponsored transfer got relabeled
