"""Public read API (+ token-protected registry writes). OpenAPI docs at /docs."""

from __future__ import annotations

import hmac
from collections.abc import Iterator, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import ColumnElement, and_, case, distinct, func, literal, select, tuple_
from sqlalchemy.orm import Session

from tracker import chain
from tracker.api.schemas import (
    AssetVolume,
    IndexTxIn,
    IndexTxItem,
    IndexTxOut,
    NetworkParam,
    Overview,
    Page,
    PartyStat,
    PaymentOut,
    RecentPage,
    RegistryIn,
    RegistryOut,
    RegistryResult,
    TimeBucket,
    Timeseries,
)
from tracker.config import Network, get_settings
from tracker.db import session_factory
from tracker.index_tx import index_hashes
from tracker.models import IngestCursor, PaymentRow, RegistryAccount
from tracker.registry_seed import USD_STABLES
from tracker.rpc import HttpTransport, StellarRpc
from tracker.store import seed_registry, upsert_registry_account

settings = get_settings()
app = FastAPI(
    title="Agent Payments Tracker API",
    version="0.1.0",
    description="x402 and MPP agent payments indexed from Stellar. "
    "Protocol attribution rules: see docs/PAYMENT_FORMAT.md in the repo.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.api_cors_origins.split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)

EXPLORER = {
    "testnet": "https://stellar.expert/explorer/testnet/tx/",
    "mainnet": "https://stellar.expert/explorer/public/tx/",
}
P = PaymentRow


def get_db() -> Iterator[Session]:
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


DB = Annotated[Session, Depends(get_db)]


def require_admin(x_admin_token: Annotated[str | None, Header()] = None) -> None:
    expected = settings.admin_token
    if not expected or not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise HTTPException(401, "missing or wrong X-Admin-Token")


Admin = Annotated[None, Depends(require_admin)]


def get_rpc_factory() -> Any:
    """Dependency returning network -> StellarRpc; overridden in tests."""
    return lambda network: StellarRpc(HttpTransport(settings.rpc_url_for(network), max_retries=3))


Net = Annotated[NetworkParam, Query(description="testnet or mainnet")]
Protocols = Annotated[
    list[Literal["x402", "mpp", "unknown"]] | None,
    Query(description="Filter by protocol label; repeatable. Default: all"),
]
Since = Annotated[datetime | None, Query(description="Inclusive lower bound (ISO 8601)")]
Until = Annotated[datetime | None, Query(description="Exclusive upper bound (ISO 8601)")]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def _filters(
    network: str, protocol: Sequence[str] | None, since: datetime | None, until: datetime | None
) -> ColumnElement[bool]:
    conds: list[ColumnElement[bool]] = [P.network == network]
    if protocol:
        conds.append(P.protocol.in_(protocol))
    if since:
        conds.append(P.created_at >= since)
    if until:
        conds.append(P.created_at < until)
    return and_(*conds)


def _usd_expr() -> ColumnElement[Any]:
    return func.coalesce(
        func.sum(
            case(
                (P.asset_code.in_(sorted(USD_STABLES)), P.amount / func.power(literal(10), P.decimals)),
                else_=0,
            )
        ),
        0,
    )


def _dec(v: Any) -> str:
    d = Decimal(v or 0).quantize(Decimal("0.0000001"))
    return format(d.normalize(), "f") if d else "0"


def _labels(db: Session, network: str, addresses: list[str]) -> dict[str, str]:
    if not addresses:
        return {}
    rows = db.execute(
        select(RegistryAccount.address, RegistryAccount.label).where(
            RegistryAccount.network == network, RegistryAccount.address.in_(addresses)
        )
    )
    return {a: lbl for a, lbl in rows}


@app.on_event("startup")
def _seed() -> None:
    s = session_factory()()
    try:
        seed_registry(s)
        s.commit()
    finally:
        s.close()


@app.get("/health", tags=["meta"])
def health(db: DB) -> dict[str, Any]:
    cursors = db.scalars(select(IngestCursor)).all()
    return {
        "ok": True,
        "networks": {
            c.network: {
                "indexed_through": c.last_ledger,
                "chain_head": c.latest_seen_ledger,
                "updated_at": c.updated_at,
            }
            for c in cursors
        },
    }


@app.get("/stats/overview", response_model=Overview, tags=["stats"])
def overview(
    db: DB, network: Net = "testnet", protocol: Protocols = None, since: Since = None, until: Until = None
) -> Overview:
    where = _filters(network, protocol, since, until)
    row = db.execute(
        select(
            func.count(),
            _usd_expr(),
            func.count(distinct(P.payer)),
            func.count(distinct(P.payee)),
            func.min(P.created_at),
            func.max(P.created_at),
        ).where(where)
    ).one()
    by_proto = dict(db.execute(select(P.protocol, func.count()).where(where).group_by(P.protocol)).all())
    cur = db.get(IngestCursor, network)
    return Overview(
        network=network,
        payments=row[0],
        by_protocol=by_proto,
        usd_volume=_dec(row[1]),
        unique_payers=row[2],
        unique_merchants=row[3],
        first_payment_at=row[4],
        last_payment_at=row[5],
        indexed_through_ledger=cur.last_ledger if cur else None,
        chain_head_ledger=cur.latest_seen_ledger if cur else None,
        cursor_updated_at=cur.updated_at if cur else None,
    )


@app.get("/stats/timeseries", response_model=Timeseries, tags=["stats"])
def timeseries(
    db: DB,
    network: Net = "testnet",
    interval: Literal["hour", "day"] = "day",
    protocol: Protocols = None,
    since: Since = None,
    until: Until = None,
) -> Timeseries:
    bucket = func.date_trunc(interval, P.created_at).label("bucket")
    rows = db.execute(
        select(bucket, P.protocol, func.count(), _usd_expr())
        .where(_filters(network, protocol, since, until))
        .group_by(bucket, P.protocol)
        .order_by(bucket)
    ).all()
    agg: dict[datetime, dict[str, Any]] = {}
    for ts, proto, cnt, usd in rows:
        b = agg.setdefault(ts, {"count": 0, "usd": Decimal(0), "by": {}})
        b["count"] += cnt
        b["usd"] += Decimal(usd)
        b["by"][proto] = cnt
    return Timeseries(
        network=network,
        interval=interval,
        buckets=[
            TimeBucket(ts=ts, count=v["count"], usd_volume=_dec(v["usd"]), by_protocol=v["by"])
            for ts, v in agg.items()
        ],
    )


def _top(
    db: Session,
    column: Any,
    other: Any,
    network: str,
    protocol: Sequence[str] | None,
    since: datetime | None,
    until: datetime | None,
    order_by: str,
    limit: int,
    offset: int,
) -> Page[PartyStat]:
    where = _filters(network, protocol, since, until)
    usd = _usd_expr().label("usd")
    cnt = func.count().label("cnt")
    q = (
        select(
            column,
            cnt,
            usd,
            func.count(distinct(other)),
            func.array_agg(distinct(P.protocol)),
            func.max(P.created_at),
        )
        .where(where)
        .group_by(column)
        .order_by((usd if order_by == "volume" else cnt).desc(), column)
        .limit(limit)
        .offset(offset)
    )
    rows = db.execute(q).all()
    total = db.scalar(select(func.count(distinct(column))).where(where)) or 0
    labels = _labels(db, network, [r[0] for r in rows])
    return Page[PartyStat](
        items=[
            PartyStat(
                address=r[0],
                label=labels.get(r[0]),
                count=r[1],
                usd_volume=_dec(r[2]),
                counterparties=r[3],
                protocols=sorted(r[4]),
                last_seen=r[5],
            )
            for r in rows
        ],
        limit=limit,
        offset=offset,
        total=total,
    )


@app.get("/merchants/top", response_model=Page[PartyStat], tags=["leaderboards"])
def merchants_top(
    db: DB,
    network: Net = "testnet",
    protocol: Protocols = None,
    since: Since = None,
    until: Until = None,
    order_by: Literal["volume", "count"] = "volume",
    limit: Limit = 10,
    offset: Offset = 0,
) -> Page[PartyStat]:
    """Payees ranked by USD-stablecoin volume (or payment count). `counterparties` = unique payers."""
    return _top(db, P.payee, P.payer, network, protocol, since, until, order_by, limit, offset)


@app.get("/payers/top", response_model=Page[PartyStat], tags=["leaderboards"])
def payers_top(
    db: DB,
    network: Net = "testnet",
    protocol: Protocols = None,
    since: Since = None,
    until: Until = None,
    order_by: Literal["volume", "count"] = "volume",
    limit: Limit = 10,
    offset: Offset = 0,
) -> Page[PartyStat]:
    """Paying agents ranked by volume (or count). `counterparties` = unique merchants paid."""
    return _top(db, P.payer, P.payee, network, protocol, since, until, order_by, limit, offset)


@app.get("/assets/breakdown", response_model=list[AssetVolume], tags=["stats"])
def assets_breakdown(
    db: DB, network: Net = "testnet", protocol: Protocols = None, since: Since = None, until: Until = None
) -> list[AssetVolume]:
    rows = db.execute(
        select(
            P.asset_code,
            P.token_contract,
            func.count(),
            func.sum(P.amount / func.power(literal(10), P.decimals)),
        )
        .where(_filters(network, protocol, since, until))
        .group_by(P.asset_code, P.token_contract)
        .order_by(func.count().desc())
    ).all()
    return [AssetVolume(asset_code=r[0], token_contract=r[1], count=r[2], volume=_dec(r[3])) for r in rows]


@app.get("/payments/recent", response_model=RecentPage, tags=["payments"])
def payments_recent(
    db: DB,
    network: Net = "testnet",
    protocol: Protocols = None,
    since: Since = None,
    until: Until = None,
    payer: str | None = None,
    payee: str | None = None,
    before: Annotated[
        str | None, Query(description="Keyset cursor: `next_cursor` of the previous page")
    ] = None,
    limit: Limit = 25,
) -> RecentPage:
    conds = [_filters(network, protocol, since, until)]
    if payer:
        conds.append(P.payer == payer)
    if payee:
        conds.append(P.payee == payee)
    if before:
        ts, row_id = _parse_cursor(before)
        # Rows are ordered by (created_at, id); the cursor must use the same key or pages overlap.
        conds.append(tuple_(P.created_at, P.id) < tuple_(literal(ts), literal(row_id)))
    rows = db.scalars(select(P).where(*conds).order_by(P.created_at.desc(), P.id.desc()).limit(limit)).all()
    labels = _labels(db, network, list({r.payee for r in rows}))
    items = [
        PaymentOut(
            id=r.id,
            tx_hash=r.tx_hash,
            ledger=r.ledger,
            created_at=r.created_at,
            protocol=r.protocol,
            kind=r.kind,
            payer=r.payer,
            payee=r.payee,
            payee_label=labels.get(r.payee),
            asset_code=r.asset_code,
            token_contract=r.token_contract,
            amount=_dec(Decimal(r.amount) / (Decimal(10) ** r.decimals)),
            submitter=r.submitter,
            attribution=r.attribution,
            explorer_url=EXPLORER[network] + r.tx_hash,
        )
        for r in rows
    ]
    last = rows[-1] if len(rows) == limit else None
    return RecentPage(items=items, next_cursor=f"{last.created_at.isoformat()}_{last.id}" if last else None)


def _parse_cursor(cursor: str) -> tuple[datetime, int]:
    try:
        ts, _, row_id = cursor.rpartition("_")
        return datetime.fromisoformat(ts), int(row_id)
    except ValueError:
        raise HTTPException(422, "invalid cursor") from None


@app.get("/registry", response_model=list[RegistryOut], tags=["registry"])
def registry_list(db: DB, network: Net = "testnet") -> list[RegistryOut]:
    rows = db.scalars(
        select(RegistryAccount)
        .where(RegistryAccount.network == network)
        .order_by(RegistryAccount.role, RegistryAccount.label)
    ).all()
    return [RegistryOut.model_validate(r, from_attributes=True) for r in rows]


@app.post("/registry", response_model=RegistryResult, tags=["registry"])
def registry_add(body: RegistryIn, db: DB, _admin: Admin) -> RegistryResult:
    """Register a facilitator/merchant so its payments get a protocol label. Requires ADMIN_TOKEN.
    Existing unattributed sponsored transfers involving the address are relabeled."""
    n = upsert_registry_account(
        db, body.network, body.address, body.role, body.protocol, body.label, body.evidence
    )
    db.commit()
    row = db.get(RegistryAccount, (body.network, body.address))
    assert row is not None
    return RegistryResult(account=RegistryOut.model_validate(row, from_attributes=True), relabeled_payments=n)


@app.post("/index/tx", response_model=IndexTxOut, tags=["registry"])
def index_tx(
    body: IndexTxIn, db: DB, _admin: Admin, rpc_factory: Annotated[Any, Depends(get_rpc_factory)]
) -> IndexTxOut:
    """Fetch and classify these transactions now instead of waiting for the ingester to reach
    their ledger. Idempotent. Requires ADMIN_TOKEN (it makes outgoing RPC calls)."""
    network: Network = body.network
    rpc: StellarRpc = rpc_factory(network)
    results = index_hashes(
        db,
        rpc,
        network,
        body.tx_hashes,
        wasm_lookup=lambda cid: chain.contract_wasm_hash(rpc, cid),
        token_lookup=lambda cid: chain.token_meta(rpc, network, cid),
    )
    db.commit()
    return IndexTxOut(
        results=[IndexTxItem(tx_hash=r.tx_hash, status=r.status, payments=r.payments) for r in results]
    )
