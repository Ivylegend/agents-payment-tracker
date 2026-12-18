"""Ingestion worker: backfill from a start ledger, then follow the chain head.

- Resumable: the last fully processed ledger is stored in `ingest_cursor` per network.
- Idempotent: payments are upserted on (network, tx_hash, op_index, leg). Reprocessing a ledger
  after a crash is harmless.
- Resilient: RPC calls retry with exponential backoff (rpc.HttpTransport). The loop itself survives
  any error, waits, and resumes from the DB cursor.

Run: python -m tracker.ingest
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Engine

from tracker import chain
from tracker.classifier import Payment, classify
from tracker.config import Settings, get_settings
from tracker.db import get_engine, session_scope
from tracker.decode import decode_tx, is_soroban_candidate
from tracker.rpc import HttpTransport, RpcError, StellarRpc
from tracker.store import get_cursor, load_registry, save_payments, seed_registry, set_cursor, token_resolver

log = logging.getLogger("tracker.ingest")


@dataclass
class StepResult:
    txs: int
    payments: int
    done_through: int
    caught_up: bool


class Ingester:
    def __init__(
        self,
        rpc: StellarRpc,
        engine: Engine,
        network: str,
        *,
        start_ledger: int = -17280,
        page_limit: int = 200,
        wasm_lookup: Callable[[str], str | None] | None = None,
        token_lookup: Callable[[str], tuple[str, int]] | None = None,
    ) -> None:
        self.rpc = rpc
        self.engine = engine
        self.network = network
        self.start_ledger = start_ledger
        self.page_limit = page_limit
        self.wasm_lookup = wasm_lookup or (lambda cid: chain.contract_wasm_hash(rpc, cid))
        self.token_lookup = token_lookup or (lambda cid: chain.token_meta(rpc, network, cid))
        self._rpc_cursor: str | None = None
        self._next_ledger: int | None = None

    # -------------------------------------------------------------- start position
    def resolve_start(self) -> int:
        health = self.rpc.health()
        oldest, latest = int(health["oldestLedger"]), int(health["latestLedger"])
        with session_scope(self.engine) as s:
            cur = get_cursor(s, self.network)
            if cur is not None:
                wanted = cur.last_ledger + 1
            else:
                wanted = self.start_ledger if self.start_ledger > 0 else latest + self.start_ledger
        if wanted < oldest:
            log.warning(
                "ledger %d is older than RPC retention (oldest=%d); starting at %d. "
                "Ledgers %d..%d are NOT indexed (use an RPC with longer retention).",
                wanted,
                oldest,
                oldest,
                wanted,
                oldest - 1,
            )
            wanted = oldest
        return wanted

    # -------------------------------------------------------------- one page
    def step(self) -> StepResult:
        if self._rpc_cursor is None and self._next_ledger is None:
            self._next_ledger = self.resolve_start()
            log.info("[%s] starting at ledger %d", self.network, self._next_ledger)
        try:
            if self._rpc_cursor:
                res = self.rpc.get_transactions(cursor=self._rpc_cursor, limit=self.page_limit)
            else:
                res = self.rpc.get_transactions(start_ledger=self._next_ledger, limit=self.page_limit)
        except RpcError as e:
            if e.code == -32600 and "start" in e.message.lower():
                # Ahead of the chain head (nothing new yet) or behind retention: re-resolve next time.
                self._next_ledger = None
                return StepResult(0, 0, -1, True)
            raise

        txs: list[dict[str, Any]] = res.get("transactions") or []
        latest = int(res.get("latestLedger", 0))
        payments = self._classify_page(txs)
        full_page = len(txs) >= self.page_limit
        # A full page may stop mid-ledger, so only ledgers before the last one are complete.
        done_through = int(txs[-1]["ledger"]) - 1 if full_page else latest

        with session_scope(self.engine) as s:
            tokens = token_resolver(s, self.network, self.token_lookup)
            saved = save_payments(s, self.network, payments, tokens)
            if done_through > 0:
                set_cursor(s, self.network, done_through, latest)

        self._rpc_cursor = res.get("cursor") or self._rpc_cursor
        self._next_ledger = None
        return StepResult(len(txs), saved, done_through, caught_up=not full_page)

    def _classify_page(self, txs: list[dict[str, Any]]) -> list[Payment]:
        out: list[Payment] = []
        with session_scope(self.engine) as s:
            registry = load_registry(s, self.network, self.wasm_lookup)
            for rec in txs:
                if rec.get("status") != "SUCCESS" or not is_soroban_candidate(rec["envelopeXdr"]):
                    continue
                try:
                    out.extend(classify(decode_tx(rec), registry))
                except Exception:  # one undecodable tx must not stall the chain
                    log.exception("failed to decode/classify tx %s", rec.get("txHash"))
        return out

    # -------------------------------------------------------------- parallel backfill
    def _process_range(self, first: int, end: int) -> int:
        """Ingest ledgers [first, end) independently of the shared cursor. Idempotent."""
        saved, cursor = 0, None
        while True:
            if cursor:
                res = self.rpc.get_transactions(cursor=cursor, limit=self.page_limit)
            else:
                res = self.rpc.get_transactions(start_ledger=first, limit=self.page_limit)
            txs: list[dict[str, Any]] = res.get("transactions") or []
            in_range = [t for t in txs if int(t["ledger"]) < end]
            payments = self._classify_page(in_range)
            if payments:
                with session_scope(self.engine) as s:
                    saved += save_payments(
                        s, self.network, payments, token_resolver(s, self.network, self.token_lookup)
                    )
            if len(in_range) < len(txs) or len(txs) < self.page_limit:
                return saved
            cursor = res.get("cursor")

    def backfill(self, workers: int = 4, chunk: int = 1000) -> None:
        """Catch up to the chain head with `workers` concurrent ledger ranges. The DB cursor only
        advances over a contiguous prefix of finished chunks, so a crash never skips ledgers."""
        start = self.resolve_start()
        head = int(self.rpc.health()["latestLedger"])
        if workers <= 1 or head - start < 2 * chunk:
            return
        ranges = [(a, min(a + chunk, head + 1)) for a in range(start, head + 1, chunk)]
        log.info(
            "[%s] parallel backfill %d..%d in %d chunks x %d workers",
            self.network,
            start,
            head,
            len(ranges),
            workers,
        )
        finished: set[int] = set()
        next_idx = 0
        total = 0
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futures = {ex.submit(self._process_range, a, b): i for i, (a, b) in enumerate(ranges)}
            try:
                for fut in as_completed(futures):
                    total += fut.result()
                    finished.add(futures[fut])
                    advanced = False
                    while next_idx in finished:
                        next_idx += 1
                        advanced = True
                    if advanced:
                        done_through = ranges[next_idx - 1][1] - 1
                        with session_scope(self.engine) as s:
                            set_cursor(s, self.network, done_through, head)
                        log.info(
                            "[%s] backfill done through %d (%d/%d chunks, %d payments)",
                            self.network,
                            done_through,
                            next_idx,
                            len(ranges),
                            total,
                        )
            except BaseException:
                ex.shutdown(cancel_futures=True)
                raise
        self._rpc_cursor = None
        self._next_ledger = None

    # -------------------------------------------------------------- loop
    def run_forever(
        self,
        poll_interval_s: float = 5.0,
        stop: Callable[[], bool] = lambda: False,
        backfill_workers: int = 1,
        backfill_chunk: int = 1000,
    ) -> None:
        if backfill_workers > 1:
            while not stop():
                try:
                    self.backfill(backfill_workers, backfill_chunk)
                    break
                except Exception:
                    log.exception("[%s] backfill failed; resuming from cursor in 10s", self.network)
                    time.sleep(10)
        backoff = poll_interval_s
        while not stop():
            try:
                r = self.step()
                backoff = poll_interval_s
                if r.payments or not r.caught_up:
                    log.info(
                        "[%s] %d txs, %d new payments, done through %d",
                        self.network,
                        r.txs,
                        r.payments,
                        r.done_through,
                    )
                if r.caught_up:
                    time.sleep(poll_interval_s)
            except Exception:
                log.exception("[%s] ingest step failed; retrying in %.0fs", self.network, backoff)
                self._rpc_cursor = None
                self._next_ledger = None
                time.sleep(backoff)
                backoff = min(backoff * 2, 120)


def build_from_settings(settings: Settings) -> Ingester:
    rpc = StellarRpc(HttpTransport(settings.resolved_rpc_url(), max_retries=settings.rpc_max_retries))
    return Ingester(
        rpc,
        get_engine(settings.database_url),
        settings.network,
        start_ledger=settings.start_ledger,
        page_limit=settings.page_limit,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = get_settings()
    with session_scope(get_engine(settings.database_url)) as s:
        seed_registry(s)
    ing = build_from_settings(settings)
    log.info("ingesting %s from %s", settings.network, settings.resolved_rpc_url())
    ing.run_forever(
        settings.poll_interval_s,
        backfill_workers=settings.backfill_workers,
        backfill_chunk=settings.backfill_chunk,
    )


if __name__ == "__main__":
    main()
