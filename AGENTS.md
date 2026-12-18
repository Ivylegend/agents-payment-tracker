# AGENTS.md

Notes for coding agents (and humans) working in this repo.

## Layout

- `backend/`: Python 3.12 package `tracker` (FastAPI API, ingester, classifier, Alembic migrations, tests)
- `frontend/`: Next.js 16 App Router dashboard. Read `frontend/AGENTS.md` first: this Next.js version differs from older ones; its docs are in `node_modules/next/dist/docs`.
- `traffic/`: TypeScript sample-traffic generator (real testnet x402 + MPP payments)
- `docs/PAYMENT_FORMAT.md`: the on-chain format and detection rules. **Change the classifier only together with this doc and a real-tx fixture.**

## Run

One command:

```bash
docker compose up --build            # dashboard :3000, API :8000/docs; runs sample traffic once
docker compose run --rm traffic      # make more real testnet x402/MPP payments
```

Natively (Postgres 16 running, `DATABASE_URL` exported):

```bash
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn tracker.api.main:app --port 8000
NETWORK=testnet uv run python -m tracker.ingest
NETWORK=mainnet START_LEDGER=-720 BACKFILL_WORKERS=1 uv run python -m tracker.ingest
uv run python -m tracker.horizon_backfill --network mainnet --max-pages 30
cd ../frontend && npm ci && API_URL=http://localhost:8000 npm run dev
cd ../traffic && npm ci && ADMIN_TOKEN=dev-admin-token npm run traffic -- --x402 3 --mpp 2
```

## Check before committing

CI (`.github/workflows/ci.yml`) runs all of this plus `alembic check` and a Docker Compose smoke test.

```bash
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy tracker
TEST_DATABASE_URL=postgresql+psycopg://tracker@localhost:5432/tracker_test uv run pytest
cd ../frontend && npm run lint && npx tsc --noEmit && npm run build
cd ../traffic && npm run typecheck
```

## Rules

- Never guess attribution. A transfer with the sponsored shape whose submitter is unknown stays `unknown`. To attribute it, add the account to `backend/tracker/registry_seed.py` with evidence, or use `POST /registry`.
- The classifier is pure: no I/O. Chain lookups (wasm hash, token metadata) are injected.
- New classifier rules need a fixture recorded from a real tx: `uv run python scripts/fetch_fixture.py <network> <tx_hash> <name>`.
- Never commit secrets. `traffic/.keys*.json` holds testnet keys and is gitignored.
- Keep `@stellar/stellar-sdk` pinned to 16.4.1 in `traffic/` (see README, Stack choices).
