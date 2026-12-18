"""Targeted history backfill through Horizon for known submitter accounts.

Scanning every ledger over public RPC is rate-limited on mainnet (hundreds of txs per ledger) and
RPC only keeps about 7 days. A facilitator's own transaction history is much smaller and Horizon
keeps all of it. So for every registry account that submits payments (facilitators, routers) we
page its transactions and run them through the same classifier.

Horizon has no contract events, which is fine for sponsored transfers: those are fully described
by the envelope. MPP channel closes are not backfilled this way; they need events.

Run: python -m tracker.horizon_backfill --network mainnet [--max-pages 20]
"""

from __future__ import annotations

import argparse
import logging
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import Engine, select

from tracker import chain
from tracker.classifier import Payment, classify
from tracker.config import get_settings
from tracker.db import get_engine, session_scope
from tracker.decode import decode_tx, is_soroban_candidate
from tracker.models import RegistryAccount
from tracker.rpc import HttpTransport, StellarRpc
from tracker.store import load_registry, save_payments, seed_registry, token_resolver

log = logging.getLogger("tracker.horizon_backfill")

HORIZON = {"testnet": "https://horizon-testnet.stellar.org", "mainnet": "https://horizon.stellar.org"}
SUBMITTER_ROLES = ("facilitator", "router")


def horizon_to_record(tx: dict[str, Any]) -> dict[str, Any]:
    created = datetime.fromisoformat(tx["created_at"].replace("Z", "+00:00"))
    return {
        "txHash": tx["hash"],
        "ledger": tx["ledger"],
        "createdAt": str(int(created.timestamp())),
        "status": "SUCCESS" if tx.get("successful", True) else "FAILED",
        "envelopeXdr": tx["envelope_xdr"],
    }


def backfill_account(
    client: httpx.Client,
    horizon: str,
    engine: Engine,
    network: str,
    address: str,
    rpc: StellarRpc,
    max_pages: int,
) -> int:
    url: str | None = f"{horizon}/accounts/{address}/transactions?order=desc&limit=200&include_failed=false"
    saved = pages = 0
    while url and pages < max_pages:
        resp = client.get(url)
        if resp.status_code == 404:
            log.warning("[%s] %s not found on Horizon", network, address)
            return 0
        resp.raise_for_status()
        body = resp.json()
        records = body["_embedded"]["records"]
        if not records:
            break
        payments: list[Payment] = []
        with session_scope(engine) as s:
            reg = load_registry(s, network, lambda cid: chain.contract_wasm_hash(rpc, cid))
            for tx in records:
                if not is_soroban_candidate(tx["envelope_xdr"]):
                    continue
                payments.extend(classify(decode_tx(horizon_to_record(tx)), reg))
            saved += save_payments(
                s,
                network,
                payments,
                token_resolver(s, network, lambda cid: chain.token_meta(rpc, network, cid)),
            )
        pages += 1
        url = body["_links"]["next"]["href"] if len(records) == 200 else None
        log.info(
            "[%s] %s page %d: %d txs, %d payments (%d new so far)",
            network,
            address[:8],
            pages,
            len(records),
            len(payments),
            saved,
        )
    return saved


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", choices=["testnet", "mainnet"], default=get_settings().network)
    ap.add_argument("--max-pages", type=int, default=20, help="200 txs per page, per account")
    ap.add_argument("--address", help="only this account (default: all facilitators/routers in registry)")
    args = ap.parse_args()

    settings = get_settings()
    engine = get_engine(settings.database_url)
    with session_scope(engine) as s:
        seed_registry(s)
        addresses = (
            [args.address]
            if args.address
            else list(
                s.scalars(
                    select(RegistryAccount.address).where(
                        RegistryAccount.network == args.network, RegistryAccount.role.in_(SUBMITTER_ROLES)
                    )
                )
            )
        )
    rpc_url = settings.rpc_url if settings.network == args.network and settings.rpc_url else None
    from tracker.config import DEFAULT_RPC

    rpc = StellarRpc(HttpTransport(rpc_url or DEFAULT_RPC[args.network]))
    total = 0
    with httpx.Client(timeout=60, headers={"User-Agent": "agent-payments-tracker/0.1"}) as client:
        for addr in addresses:
            total += backfill_account(
                client, HORIZON[args.network], engine, args.network, addr, rpc, args.max_pages
            )
    log.info(
        "[%s] horizon backfill done: %d new payments from %d accounts", args.network, total, len(addresses)
    )


if __name__ == "__main__":
    main()
