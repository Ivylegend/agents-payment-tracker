"""Record a real transaction as a test fixture (getTransactions-item shape).

Usage: python scripts/fetch_fixture.py <testnet|mainnet> <tx_hash> <name>

Uses Stellar RPC getTransaction while the tx is inside the RPC retention window (~7 days),
which includes contract events. Older txs fall back to Horizon, which provides the envelope
only (no events); the fixture records `"source": "horizon"` so tests know.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import httpx

RPC = {"testnet": "https://soroban-testnet.stellar.org", "mainnet": "https://mainnet.sorobanrpc.com"}
HORIZON = {"testnet": "https://horizon-testnet.stellar.org", "mainnet": "https://horizon.stellar.org"}
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def main() -> None:
    network, tx_hash, name = sys.argv[1:4]
    r = httpx.post(
        RPC[network],
        json={"jsonrpc": "2.0", "id": 1, "method": "getTransaction", "params": {"hash": tx_hash}},
        timeout=30,
    ).json()["result"]
    if r.get("status") in ("SUCCESS", "FAILED"):
        rec = {
            k: r[k]
            for k in (
                "status",
                "txHash",
                "ledger",
                "createdAt",
                "applicationOrder",
                "feeBump",
                "envelopeXdr",
                "resultXdr",
                "resultMetaXdr",
                "events",
            )
            if k in r
        }
        rec["txHash"] = tx_hash
        source = "rpc"
    else:
        h = httpx.get(f"{HORIZON[network]}/transactions/{tx_hash}", timeout=30).json()
        created = int(datetime.fromisoformat(h["created_at"].replace("Z", "+00:00")).timestamp())
        rec = {
            "status": "SUCCESS" if h["successful"] else "FAILED",
            "txHash": tx_hash,
            "ledger": h["ledger"],
            "createdAt": str(created),
            "envelopeXdr": h["envelope_xdr"],
            "resultXdr": h["result_xdr"],
        }
        source = "horizon"
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{name}.json"
    path.write_text(json.dumps({"network": network, "source": source, "record": rec}, indent=1))
    print(f"wrote {path} ({source})")


if __name__ == "__main__":
    main()
