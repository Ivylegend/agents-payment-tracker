"""Chain lookups the classifier and store need: contract wasm hashes and token metadata."""

from __future__ import annotations

import logging

from stellar_sdk import Account, Address, Keypair, Network, TransactionBuilder, scval
from stellar_sdk import xdr as X

from tracker.rpc import StellarRpc

log = logging.getLogger(__name__)

PASSPHRASE = {"testnet": Network.TESTNET_NETWORK_PASSPHRASE, "mainnet": Network.PUBLIC_NETWORK_PASSPHRASE}


def contract_wasm_hash(rpc: StellarRpc, contract_id: str) -> str | None:
    """Return the wasm hash of a contract instance, or None (SAC / missing / not a contract)."""
    if not contract_id.startswith("C"):
        return None
    key = X.LedgerKey(
        X.LedgerEntryType.CONTRACT_DATA,
        contract_data=X.LedgerKeyContractData(
            Address(contract_id).to_xdr_sc_address(),
            X.SCVal(X.SCValType.SCV_LEDGER_KEY_CONTRACT_INSTANCE),
            X.ContractDataDurability.PERSISTENT,
        ),
    )
    entries = rpc.get_ledger_entries([key.to_xdr()])
    if not entries:
        return None
    data = X.LedgerEntryData.from_xdr(entries[0]["xdr"])
    executable = data.contract_data.val.instance.executable
    if executable.wasm_hash is None:
        return None
    return str(executable.wasm_hash.hash.hex())


def _simulate_view(rpc: StellarRpc, network: str, contract_id: str, fn: str) -> object | None:
    # Simulation does not need a funded source account; use a throwaway key.
    src = Account(Keypair.random().public_key, 0)
    tx = (
        TransactionBuilder(src, PASSPHRASE[network], base_fee=100)
        .append_invoke_contract_function_op(contract_id, fn, [])
        .set_timeout(30)
        .build()
    )
    res = rpc.simulate(tx.to_xdr())
    results = res.get("results") or []
    if res.get("error") or not results:
        return None
    value: object = scval.to_native(X.SCVal.from_xdr(results[0]["xdr"]))
    return value


def token_meta(rpc: StellarRpc, network: str, contract_id: str) -> tuple[str, int]:
    """(symbol, decimals) via SEP-41 view functions; falls back to a short contract tag."""
    try:
        sym = _simulate_view(rpc, network, contract_id, "symbol")
        dec = _simulate_view(rpc, network, contract_id, "decimals")
        code = sym.decode() if isinstance(sym, bytes) else str(sym) if sym is not None else None
        if code == "native":
            code = "XLM"
        if code and isinstance(dec, int):
            return code[:16], dec
    except Exception as e:  # token metadata must never stop ingestion
        log.warning("token meta lookup failed for %s: %s", contract_id, e)
    return f"C…{contract_id[-4:]}", 7
