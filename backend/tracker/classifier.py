"""Pure classifier: TxView + Registry → payments.

Rules are documented in docs/PAYMENT_FORMAT.md. This module performs no I/O. Anything that needs
chain lookups (contract wasm hashes) is behind the `Registry` protocol.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from tracker.decode import ADDRESS_CRED_TYPES, OpView, TxView

PaymentProtocol = Literal["x402", "mpp", "unknown"]
Kind = Literal["sponsored_transfer", "direct_transfer", "channel_close"]


@dataclass(frozen=True)
class RegistryHit:
    address: str
    role: str
    protocol: PaymentProtocol
    label: str


class Registry(Protocol):
    def lookup(self, address: str) -> RegistryHit | None: ...

    def is_mpp_channel(self, contract_id: str) -> bool: ...


@dataclass(frozen=True)
class Payment:
    tx_hash: str
    op_index: int
    leg: int
    ledger: int
    created_at: datetime
    protocol: PaymentProtocol
    kind: Kind
    payer: str
    payee: str
    token_contract: str
    amount: int
    submitter: str  # fee-paying account
    tx_source: str
    attribution: str  # human-readable evidence for the protocol label


def _transfer_amount(data: object) -> int | None:
    if isinstance(data, int):
        return data
    if isinstance(data, dict) and isinstance(data.get("amount"), int):
        return int(data["amount"])
    return None


def _is_transfer_event(topics: tuple[object, ...]) -> bool:
    return len(topics) >= 3 and topics[0] == "transfer"


def _attribute(tx: TxView, payee: str, reg: Registry) -> tuple[PaymentProtocol, str]:
    """Submitter first (fee source, then inner source), then payee."""
    for who, addr in (("fee source", tx.fee_source), ("tx source", tx.source), ("payee", payee)):
        hit = reg.lookup(addr)
        if hit is not None:
            return hit.protocol, f"{who} is {hit.role}: {hit.label}"
    return "unknown", "sponsored SEP-41 transfer; submitter not in registry"


def _sponsored_transfer(tx: TxView, op: OpView, reg: Registry) -> Payment | None:
    """x402 `exact` / sponsored MPP charge shape: one transfer(from, to, amount) whose `from`
    authorizes through an address credential while someone else submits the tx."""
    if op.function != "transfer" or len(op.args) != 3 or op.contract_id is None:
        return None
    frm, to, amount = op.args
    if not (isinstance(frm, str) and isinstance(to, str) and isinstance(amount, int)) or amount <= 0:
        return None
    signed_by_payer = any(
        a.cred_type in ADDRESS_CRED_TYPES
        and a.address == frm
        and a.root_contract == op.contract_id
        and a.root_function == "transfer"
        for a in op.auth
    )
    if not signed_by_payer or frm == tx.source:
        return None
    protocol, why = _attribute(tx, to, reg)
    return Payment(
        tx.hash,
        op.index,
        0,
        tx.ledger,
        tx.created_at,
        protocol,
        "sponsored_transfer",
        frm,
        to,
        op.contract_id,
        amount,
        tx.fee_source,
        tx.source,
        why,
    )


def _direct_transfer_to_known_merchant(tx: TxView, op: OpView, reg: Registry) -> Payment | None:
    """MPP push / unsponsored pull: payer submits its own transfer. Only attributable when the
    payee is a registered merchant/server with a known protocol."""
    if op.function != "transfer" or len(op.args) != 3 or op.contract_id is None:
        return None
    frm, to, amount = op.args
    if not (isinstance(frm, str) and isinstance(to, str) and isinstance(amount, int)) or amount <= 0:
        return None
    if frm != tx.source:
        return None
    hit = reg.lookup(to)
    if hit is None or hit.protocol == "unknown" or hit.role not in ("merchant", "mpp_server"):
        return None
    return Payment(
        tx.hash,
        op.index,
        0,
        tx.ledger,
        tx.created_at,
        hit.protocol,
        "direct_transfer",
        frm,
        to,
        op.contract_id,
        amount,
        tx.fee_source,
        tx.source,
        f"payer-submitted transfer to {hit.role}: {hit.label}",
    )


def _channel_close(tx: TxView, op: OpView, reg: Registry) -> Payment | None:
    """MPP channel settlement: close(amount, sig) on a one-way-channel contract. The channel emits
    a transfer of `amount` to the recipient (the payment) and refunds the rest to the funder."""
    if op.function != "close" or op.contract_id is None or not reg.is_mpp_channel(op.contract_id):
        return None
    channel = op.contract_id
    outgoing = [
        (e.contract_id, str(e.topics[2]), amt)
        for e in op.events
        if _is_transfer_event(e.topics)
        and e.topics[1] == channel
        and (amt := _transfer_amount(e.data)) is not None
        and e.contract_id is not None
    ]
    if not outgoing:
        return None
    close_amount = op.args[0] if op.args and isinstance(op.args[0], int) else None
    paid = next((o for o in outgoing if o[2] == close_amount), outgoing[0])
    refund = next((o for o in outgoing if o is not paid), None)
    token, payee, amount = paid
    if amount <= 0:
        return None
    payer = refund[1] if refund else channel
    assert token is not None
    return Payment(
        tx.hash,
        op.index,
        0,
        tx.ledger,
        tx.created_at,
        "mpp",
        "channel_close",
        payer,
        payee,
        token,
        amount,
        tx.fee_source,
        tx.source,
        f"close() on one-way-channel contract {channel}",
    )


def classify(tx: TxView, reg: Registry) -> list[Payment]:
    if not tx.successful:
        return []
    out: list[Payment] = []
    single_op = len(tx.ops) == 1
    for op in tx.ops:
        if op.type != "INVOKE_HOST_FUNCTION":
            continue
        p = _channel_close(tx, op, reg)
        if p is None and single_op:
            p = _sponsored_transfer(tx, op, reg) or _direct_transfer_to_known_merchant(tx, op, reg)
        if p is not None:
            out.append(p)
    return out
