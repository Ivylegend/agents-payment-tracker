"""SQLAlchemy models. Schema changes go through Alembic (backend/alembic/versions)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, Index, Integer, Numeric, SmallInteger, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class PaymentRow(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    network: Mapped[str] = mapped_column(String(16))
    tx_hash: Mapped[str] = mapped_column(String(64))
    op_index: Mapped[int] = mapped_column(SmallInteger)
    leg: Mapped[int] = mapped_column(SmallInteger, default=0)
    ledger: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    protocol: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(32))
    payer: Mapped[str] = mapped_column(String(69))
    payee: Mapped[str] = mapped_column(String(69))
    token_contract: Mapped[str] = mapped_column(String(56))
    asset_code: Mapped[str] = mapped_column(String(16))
    decimals: Mapped[int] = mapped_column(SmallInteger)
    amount: Mapped[Decimal] = mapped_column(Numeric(39, 0))
    submitter: Mapped[str] = mapped_column(String(56))
    tx_source: Mapped[str] = mapped_column(String(56))
    attribution: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        Index("uq_payments_tx_leg", "network", "tx_hash", "op_index", "leg", unique=True),
        Index("ix_payments_time", "network", "created_at"),
        Index("ix_payments_payee_time", "network", "payee", "created_at"),
        Index("ix_payments_payer_time", "network", "payer", "created_at"),
        Index("ix_payments_protocol_time", "network", "protocol", "created_at"),
        Index("ix_payments_submitter", "network", "submitter"),
    )


class IngestCursor(Base):
    __tablename__ = "ingest_cursor"

    network: Mapped[str] = mapped_column(String(16), primary_key=True)
    last_ledger: Mapped[int] = mapped_column(Integer)
    latest_seen_ledger: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class RegistryAccount(Base):
    __tablename__ = "registry_accounts"

    network: Mapped[str] = mapped_column(String(16), primary_key=True)
    address: Mapped[str] = mapped_column(String(56), primary_key=True)
    role: Mapped[str] = mapped_column(String(16))
    protocol: Mapped[str] = mapped_column(String(16))
    label: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(16), default="seed")  # seed | api
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ContractWasm(Base):
    __tablename__ = "contract_wasm"

    network: Mapped[str] = mapped_column(String(16), primary_key=True)
    contract_id: Mapped[str] = mapped_column(String(56), primary_key=True)
    wasm_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)


class TokenMeta(Base):
    __tablename__ = "token_meta"

    network: Mapped[str] = mapped_column(String(16), primary_key=True)
    contract_id: Mapped[str] = mapped_column(String(56), primary_key=True)
    code: Mapped[str] = mapped_column(String(16))
    decimals: Mapped[int] = mapped_column(SmallInteger)
