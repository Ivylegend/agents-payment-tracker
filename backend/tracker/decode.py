"""Decode a Stellar RPC transaction record (getTransactions item) into a plain TxView.

Everything Stellar/XDR-specific lives here so the classifier can stay a pure function over
dataclasses.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from stellar_sdk import StrKey, scval
from stellar_sdk import xdr as X

ADDRESS_CRED_TYPES = {"SOROBAN_CREDENTIALS_ADDRESS", "SOROBAN_CREDENTIALS_ADDRESS_V2"}


@dataclass(frozen=True)
class AuthView:
    cred_type: str  # e.g. SOROBAN_CREDENTIALS_ADDRESS_V2
    address: str | None  # signer address for address credentials
    expiration_ledger: int | None
    root_contract: str | None
    root_function: str | None


@dataclass(frozen=True)
class EventView:
    contract_id: str | None
    topics: tuple[Any, ...]
    data: Any


@dataclass(frozen=True)
class OpView:
    index: int
    type: str  # e.g. INVOKE_HOST_FUNCTION, PAYMENT
    contract_id: str | None = None
    function: str | None = None
    args: tuple[Any, ...] = ()
    auth: tuple[AuthView, ...] = ()
    events: tuple[EventView, ...] = ()


@dataclass(frozen=True)
class TxView:
    hash: str
    ledger: int
    created_at: datetime
    successful: bool
    fee_bump: bool
    fee_source: str  # account paying fees (fee-bump outer source, else tx source)
    source: str  # inner transaction source
    memo_type: str
    ops: tuple[OpView, ...] = field(default_factory=tuple)


# --------------------------------------------------------------------------- helpers


def _account_id(muxed: X.MuxedAccount) -> str:
    if muxed.ed25519 is not None:
        return str(StrKey.encode_ed25519_public_key(muxed.ed25519.uint256))
    # Muxed (M...) account: report the underlying G-address so per-account stats aggregate.
    return str(StrKey.encode_ed25519_public_key(muxed.med25519.ed25519.uint256))


def native(v: Any) -> Any:
    """Convert an scval-native value into plain JSON-friendly Python (addresses → strkey)."""
    if hasattr(v, "address") and isinstance(getattr(v, "address", None), str):
        return v.address
    if hasattr(v, "account_muxed"):  # MuxedAddress
        return str(v.account_muxed)
    if isinstance(v, bytes):
        try:
            return v.decode()
        except UnicodeDecodeError:
            return "0x" + v.hex()
    if isinstance(v, dict):
        return {native(k): native(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [native(x) for x in v]
    return v


class Undecodable:
    """Placeholder for values scval cannot turn into Python (e.g. maps keyed by vectors)."""

    def __repr__(self) -> str:
        return "<undecodable>"


def _sc(v: X.SCVal) -> Any:
    try:
        return native(scval.to_native(v))
    except (TypeError, ValueError):
        return Undecodable()


def _sc_address(a: X.SCAddress) -> str:
    return str(_sc(X.SCVal(X.SCValType.SCV_ADDRESS, address=a)))


def _contract_id_from_event(ev: X.ContractEvent) -> str | None:
    if ev.contract_id is None:
        return None
    raw = ev.contract_id.contract_id.hash if hasattr(ev.contract_id, "contract_id") else ev.contract_id.hash
    return str(StrKey.encode_contract(raw))


def decode_event(ev: X.ContractEvent) -> EventView:
    body = ev.body.v0
    return EventView(
        contract_id=_contract_id_from_event(ev),
        topics=tuple(_sc(t) for t in body.topics),
        data=_sc(body.data),
    )


def _auth_view(entry: X.SorobanAuthorizationEntry) -> AuthView:
    cred = entry.credentials
    cred_type = cred.type.name
    address = exp = None
    addr_creds = getattr(cred, "address", None) or getattr(cred, "address_v2", None)
    if addr_creds is not None:
        address = _sc_address(addr_creds.address)
        exp = int(addr_creds.signature_expiration_ledger.uint32)
    root = entry.root_invocation.function
    rc = rf = None
    if root.contract_fn is not None:
        rc = _sc_address(root.contract_fn.contract_address)
        rf = root.contract_fn.function_name.sc_symbol.decode()
    return AuthView(cred_type, address, exp, rc, rf)


def _events_per_op(record: dict[str, Any], n_ops: int) -> list[list[EventView]]:
    """Contract events per operation. Prefer RPC's pre-split `events.contractEventsXdr`,
    fall back to parsing TransactionMeta (v3 soroban_meta / v4 per-op events)."""
    out: list[list[EventView]] = [[] for _ in range(n_ops)]
    evs = record.get("events")
    if isinstance(evs, dict) and evs.get("contractEventsXdr") is not None:
        for i, op_events in enumerate(evs["contractEventsXdr"][:n_ops]):
            out[i] = [decode_event(X.ContractEvent.from_xdr(e)) for e in op_events]
        return out
    meta_b64 = record.get("resultMetaXdr")
    if not meta_b64:
        return out
    meta = X.TransactionMeta.from_xdr(meta_b64)
    if meta.v4 is not None:
        for i, op in enumerate(meta.v4.operations[:n_ops]):
            out[i] = [decode_event(e) for e in (op.events or [])]
    elif meta.v3 is not None and meta.v3.soroban_meta is not None and n_ops:
        out[0] = [decode_event(e) for e in meta.v3.soroban_meta.events]
    return out


def decode_tx(record: dict[str, Any]) -> TxView:
    """`record` is one item of RPC getTransactions (or a getTransaction result with txHash)."""
    env = X.TransactionEnvelope.from_xdr(record["envelopeXdr"])
    fee_bump = env.type == X.EnvelopeType.ENVELOPE_TYPE_TX_FEE_BUMP
    if fee_bump:
        inner = env.fee_bump.tx.inner_tx.v1.tx
        fee_source = _account_id(env.fee_bump.tx.fee_source)
    elif env.v1 is not None:
        inner = env.v1.tx
        fee_source = _account_id(inner.source_account)
    else:  # legacy v0 envelope: no Soroban ops possible
        src = str(StrKey.encode_ed25519_public_key(env.v0.tx.source_account_ed25519.uint256))
        return TxView(
            record["txHash"],
            int(record["ledger"]),
            _ts(record),
            record["status"] == "SUCCESS",
            False,
            src,
            src,
            env.v0.tx.memo.type.name,
            (),
        )
    source = _account_id(inner.source_account)
    events = _events_per_op(record, len(inner.operations))

    ops: list[OpView] = []
    for i, op in enumerate(inner.operations):
        body = op.body
        hf = body.invoke_host_function_op
        if hf is not None and hf.host_function.invoke_contract is not None:
            ic = hf.host_function.invoke_contract
            ops.append(
                OpView(
                    index=i,
                    type=body.type.name,
                    contract_id=_sc_address(ic.contract_address),
                    function=ic.function_name.sc_symbol.decode(),
                    args=tuple(_sc(a) for a in ic.args),
                    auth=tuple(_auth_view(a) for a in hf.auth),
                    events=tuple(events[i]),
                )
            )
        else:
            ops.append(OpView(index=i, type=body.type.name, events=tuple(events[i])))

    return TxView(
        hash=record["txHash"],
        ledger=int(record["ledger"]),
        created_at=_ts(record),
        successful=record.get("status") == "SUCCESS",
        fee_bump=fee_bump,
        fee_source=fee_source,
        source=source,
        memo_type=inner.memo.type.name,
        ops=tuple(ops),
    )


def _ts(record: dict[str, Any]) -> datetime:
    return datetime.fromtimestamp(int(record["createdAt"]), tz=UTC)


def is_soroban_candidate(envelope_b64: str) -> bool:
    """Cheap pre-filter: does the envelope contain an invokeHostFunction op at all?
    Saves full decoding of the classic-payment majority of transactions."""
    raw = base64.b64decode(envelope_b64)
    # INVOKE_HOST_FUNCTION op type is 24 (0x18), encoded as a 4-byte int somewhere in the XDR.
    return b"\x00\x00\x00\x18" in raw
