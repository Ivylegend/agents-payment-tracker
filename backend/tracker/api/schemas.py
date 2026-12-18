from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

NetworkParam = Literal["testnet", "mainnet"]


class AssetVolume(BaseModel):
    asset_code: str
    token_contract: str
    count: int
    volume: str = Field(description="Decimal string in whole units (amount / 10^decimals)")


class Overview(BaseModel):
    network: str
    payments: int
    by_protocol: dict[str, int]
    usd_volume: str = Field(description="Sum of 1:1 USD stablecoin payments (USDC, USDT0, …)")
    unique_payers: int
    unique_merchants: int
    first_payment_at: datetime | None
    last_payment_at: datetime | None
    indexed_through_ledger: int | None
    chain_head_ledger: int | None
    cursor_updated_at: datetime | None


class TimeBucket(BaseModel):
    ts: datetime
    count: int
    usd_volume: str
    by_protocol: dict[str, int]


class Timeseries(BaseModel):
    network: str
    interval: Literal["hour", "day"]
    buckets: list[TimeBucket]


class PartyStat(BaseModel):
    address: str
    label: str | None
    count: int
    usd_volume: str
    counterparties: int
    protocols: list[str]
    last_seen: datetime


class Page[T](BaseModel):
    items: list[T]
    limit: int
    offset: int
    total: int


class PaymentOut(BaseModel):
    id: int
    tx_hash: str
    ledger: int
    created_at: datetime
    protocol: str
    kind: str
    payer: str
    payee: str
    payee_label: str | None
    asset_code: str
    token_contract: str
    amount: str
    submitter: str
    attribution: str
    explorer_url: str


class RecentPage(BaseModel):
    items: list[PaymentOut]
    next_cursor: int | None = Field(description="Pass as `before_id` to get the next (older) page")


class RegistryIn(BaseModel):
    network: NetworkParam
    address: str = Field(min_length=56, max_length=56)
    role: Literal["facilitator", "merchant", "router", "mpp_server"]
    protocol: Literal["x402", "mpp", "unknown"]
    label: str = Field(max_length=200)
    evidence: str = Field(default="", max_length=500)


class RegistryOut(BaseModel):
    network: str
    address: str
    role: str
    protocol: str
    label: str
    evidence: str
    source: str


class RegistryResult(BaseModel):
    account: RegistryOut
    relabeled_payments: int
