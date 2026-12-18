"""Index specific transactions by hash, right now, without waiting for the ledger ingester.

Used by POST /index/tx (e.g. the sample-traffic script reports the txs it just made). Writes go
through the same classifier and idempotent upsert as the ingester, so the ingester reaching the
same ledger later is harmless.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from sqlalchemy.orm import Session

from tracker.classifier import classify
from tracker.decode import decode_tx
from tracker.rpc import StellarRpc
from tracker.store import load_registry, save_payments, token_resolver

IndexStatus = Literal["indexed", "already_indexed", "not_a_payment", "failed_tx", "not_found"]

_RECORD_KEYS = (
    "status",
    "ledger",
    "createdAt",
    "applicationOrder",
    "feeBump",
    "envelopeXdr",
    "resultXdr",
    "resultMetaXdr",
    "events",
)


@dataclass(frozen=True)
class IndexResult:
    tx_hash: str
    status: IndexStatus
    payments: int  # newly stored rows


def record_from_get_transaction(tx_hash: str, res: dict[str, Any]) -> dict[str, Any] | None:
    """Turn an RPC getTransaction result into the getTransactions-item shape decode_tx expects.
    Returns None while the tx is unknown to the RPC (NOT_FOUND, or outside retention)."""
    if res.get("status") not in ("SUCCESS", "FAILED"):
        return None
    rec = {k: res[k] for k in _RECORD_KEYS if k in res}
    rec["txHash"] = tx_hash
    return rec


def index_hashes(
    s: Session,
    rpc: StellarRpc,
    network: str,
    tx_hashes: Sequence[str],
    wasm_lookup: Callable[[str], str | None],
    token_lookup: Callable[[str], tuple[str, int]],
) -> list[IndexResult]:
    registry = load_registry(s, network, wasm_lookup)
    tokens = token_resolver(s, network, token_lookup)
    out: list[IndexResult] = []
    for h in dict.fromkeys(x.lower() for x in tx_hashes):  # dedupe, keep order
        rec = record_from_get_transaction(h, rpc.get_transaction(h))
        if rec is None:
            out.append(IndexResult(h, "not_found", 0))
            continue
        if rec["status"] != "SUCCESS":
            out.append(IndexResult(h, "failed_tx", 0))
            continue
        payments = classify(decode_tx(rec), registry)
        if not payments:
            out.append(IndexResult(h, "not_a_payment", 0))
            continue
        saved = save_payments(s, network, payments, tokens)
        out.append(IndexResult(h, "indexed" if saved else "already_indexed", saved))
    return out
