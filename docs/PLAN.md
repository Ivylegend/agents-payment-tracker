# Plan: Agent Payments Tracker

Deadline: **29 Dec 2026, 21:00 UTC+1**. Work in vertical slices and keep `main` runnable after every slice.

## Architecture

```
Stellar RPC (getTransactions, getLedgerEntries, simulateTransaction)
        │
  backend/tracker/ingest.py ── cursor in Postgres, retry/backoff, idempotent upserts
        │  decode.py   (XDR → TxView: sources, fee-bump, invoke args, auth creds V1/V2, contract events)
        │  classifier.py (pure: TxView + Registry → [Payment])
        ▼
  PostgreSQL (payments, ingest_cursor, registry_accounts, contract_wasm, token_meta)
        │
  backend/tracker/api (FastAPI: /stats/*, /merchants/top, /payers/top, /assets/breakdown, /payments/recent, /registry)
        │
  frontend (Next.js App Router + Tailwind + Recharts)
```

Why `getTransactions` and not `getEvents`: we need the envelope (who submitted, auth credentials)
for every candidate. Testnet is about 22 tx per ledger, so one page per ledger keeps up with the
chain easily. Mainnet also fits in a few pages per ledger.

## Schedule

| Day | Date | Goal |
|---|---|---|
| 1 | Fri 18 Dec | Research → `PAYMENT_FORMAT.md`. Scaffold. **Slice 1:** decode + classify one real x402 tx end to end (RPC → DB → API). Classifier fixtures from real txs. |
| 2 | Sat 19 Dec | Ingest loop: backfill from start ledger, follow head, cursor, retry/backoff, integration test against recorded RPC. Alembic migration with indexes. |
| 3 | Sun 20 Dec | All API endpoints with pagination and OpenAPI. Token symbol resolution. Registry endpoint plus reclassification. |
| 4 | Mon 21 Dec | Dashboard: headline stats, volume chart, top merchants and payers, asset breakdown, recent table with explorer links. |
| 5 | Tue 22 Dec | Sample traffic script: real testnet x402 (self-hosted facilitator) and MPP charge payments. MPP channel close detection verified on real demo txs. |
| 6 | Wed 23 Dec | Docker Compose one-command start. Network toggle (testnet/mainnet run as two ingesters into one DB, keyed by `network`). |
| 7 | Thu 24 Dec | Hardening: RPC outages, reorg-free finality check, retention-window guard, lint and type checks (ruff, mypy, eslint, tsc). |
| 8 | Fri 25 Dec | Buffer / holiday. |
| 9 | Sat 26 Dec | Deploy a live instance (optional). Run a mainnet backfill over the 7-day window. |
| 10 | Sun 27 Dec | README, AGENTS.md, demo video script, screenshots. Fresh-clone test. |
| 11 | Mon 28 Dec | Freeze: fix only bugs found in the fresh-clone test. Submit. |

## Definition of done per slice

After each slice, run the tests and start the app, then write down what actually works in
`docs/PROGRESS.md`.

## Rules

- No mocked numbers in the UI. Empty states say "no data yet".
- Anything not detectable is labeled `unknown` and documented, never guessed.
