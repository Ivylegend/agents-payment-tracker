"""Persistence helpers shared by the ingester and the API."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from decimal import Decimal
from typing import cast

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from tracker.classifier import Payment, PaymentProtocol, RegistryHit
from tracker.models import ContractWasm, IngestCursor, PaymentRow, RegistryAccount, TokenMeta
from tracker.registry import MemoryRegistry
from tracker.registry_seed import KNOWN_TOKENS, SEED_ACCOUNTS

TokenResolver = Callable[[str], tuple[str, int]]
WasmLookup = Callable[[str], str | None]


# ------------------------------------------------------------------ registry


def seed_registry(s: Session) -> None:
    for a in SEED_ACCOUNTS:
        stmt = insert(RegistryAccount).values(
            network=a.network,
            address=a.address,
            role=a.role,
            protocol=a.protocol,
            label=a.label,
            evidence=a.evidence,
            source="seed",
        )
        s.execute(
            stmt.on_conflict_do_update(
                index_elements=["network", "address"],
                set_={"role": a.role, "protocol": a.protocol, "label": a.label, "evidence": a.evidence},
                where=RegistryAccount.source == "seed",
            )
        )
    for network, tokens in KNOWN_TOKENS.items():
        for cid, (code, dec) in tokens.items():
            s.execute(
                insert(TokenMeta)
                .values(network=network, contract_id=cid, code=code, decimals=dec)
                .on_conflict_do_nothing()
            )


def load_registry(s: Session, network: str, wasm_lookup: WasmLookup | None = None) -> MemoryRegistry:
    rows = s.scalars(select(RegistryAccount).where(RegistryAccount.network == network)).all()
    extra = [RegistryHit(r.address, r.role, cast(PaymentProtocol, r.protocol), r.label) for r in rows]

    def resolver(contract_id: str) -> str | None:
        row = s.get(ContractWasm, (network, contract_id))
        if row is not None:
            return row.wasm_hash
        wasm = wasm_lookup(contract_id) if wasm_lookup else None
        s.merge(ContractWasm(network=network, contract_id=contract_id, wasm_hash=wasm))
        return wasm

    return MemoryRegistry(network, wasm_resolver=resolver, extra=extra)


def upsert_registry_account(
    s: Session, network: str, address: str, role: str, protocol: str, label: str, evidence: str
) -> int:
    """Add or replace an account, then relabel existing unattributed rows it explains.
    Returns how many payments were relabeled."""
    stmt = insert(RegistryAccount).values(
        network=network,
        address=address,
        role=role,
        protocol=protocol,
        label=label,
        evidence=evidence,
        source="api",
    )
    s.execute(
        stmt.on_conflict_do_update(
            index_elements=["network", "address"],
            set_={"role": role, "protocol": protocol, "label": label, "evidence": evidence, "source": "api"},
        )
    )
    res = s.execute(
        update(PaymentRow)
        .where(
            PaymentRow.network == network,
            PaymentRow.kind == "sponsored_transfer",
            PaymentRow.protocol == "unknown",
            (PaymentRow.submitter == address)
            | (PaymentRow.tx_source == address)
            | (PaymentRow.payee == address),
        )
        .values(protocol=protocol, attribution=f"relabeled: {role}: {label}")
    )
    return int(getattr(res, "rowcount", 0) or 0)


# ------------------------------------------------------------------ tokens


def token_resolver(s: Session, network: str, lookup: TokenResolver) -> TokenResolver:
    cache: dict[str, tuple[str, int]] = {}

    def resolve(contract_id: str) -> tuple[str, int]:
        if contract_id in cache:
            return cache[contract_id]
        row = s.get(TokenMeta, (network, contract_id))
        if row is None:
            code, dec = lookup(contract_id)
            row = TokenMeta(network=network, contract_id=contract_id, code=code, decimals=dec)
            s.merge(row)
        cache[contract_id] = (row.code, row.decimals)
        return cache[contract_id]

    return resolve


# ------------------------------------------------------------------ payments + cursor


def save_payments(s: Session, network: str, payments: Sequence[Payment], tokens: TokenResolver) -> int:
    if not payments:
        return 0
    values = []
    for p in payments:
        code, dec = tokens(p.token_contract)
        values.append(
            dict(
                network=network,
                tx_hash=p.tx_hash,
                op_index=p.op_index,
                leg=p.leg,
                ledger=p.ledger,
                created_at=p.created_at,
                protocol=p.protocol,
                kind=p.kind,
                payer=p.payer,
                payee=p.payee,
                token_contract=p.token_contract,
                asset_code=code,
                decimals=dec,
                amount=Decimal(p.amount),
                submitter=p.submitter,
                tx_source=p.tx_source,
                attribution=p.attribution,
            )
        )
    stmt = (
        insert(PaymentRow)
        .values(values)
        .on_conflict_do_nothing(index_elements=["network", "tx_hash", "op_index", "leg"])
        .returning(PaymentRow.id)
    )
    return len(s.execute(stmt).all())


def get_cursor(s: Session, network: str) -> IngestCursor | None:
    return s.get(IngestCursor, network)


def set_cursor(s: Session, network: str, last_ledger: int, latest_seen: int) -> None:
    stmt = insert(IngestCursor).values(
        network=network, last_ledger=last_ledger, latest_seen_ledger=latest_seen
    )
    s.execute(
        stmt.on_conflict_do_update(
            index_elements=["network"],
            set_={
                "last_ledger": func.greatest(IngestCursor.last_ledger, last_ledger),
                "latest_seen_ledger": latest_seen,
                "updated_at": func.now(),
            },
        )
    )
