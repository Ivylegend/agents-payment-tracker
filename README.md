# Agent Payments Tracker

A public dashboard of **machine-to-machine payments on Stellar**: every x402 and MPP payment an AI
agent settles on-chain, indexed straight from the ledger, on testnet and mainnet.

**Who it's for:** builders shipping paid APIs for agents (see who is paying you, and what is
working), facilitator and wallet teams (see adoption), and the Stellar ecosystem (one honest number
for "how much agent commerce is actually happening").

![Dashboard: mainnet x402 payments over the last 30 days](docs/dashboard.png)

## Live demo

![Demo: testnet and mainnet views, chart tooltips, leaderboards, live payments and the Unattributed filter](docs/demo.gif)

([MP4 version](docs/demo.mp4))

- **Dashboard:** https://agents-payment-tracker.vercel.app
- **API + OpenAPI docs:** http://agent-payments-tracker-backend-zeukhn-720bd3-189-105-50-11.sslip.io/docs (plain HTTP on a free sslip.io domain; the dashboard reaches it server-side)

The backend (Postgres, API, both ingesters) runs from [docker-compose.prod.yml](docker-compose.prod.yml)
on a Dokploy server and redeploys on every push to `main`. The dashboard is the `frontend/` folder
on Vercel. See [Deploying](#deploying).

## Run it (one command)

```bash
docker compose up --build
```

- Dashboard: http://localhost:3000
- API + OpenAPI docs: http://localhost:8000/docs

Postgres starts and migrations run first. Then the API and two ingesters start: testnet catches up
the last ~day in parallel, mainnet follows the chain head. Two one-shot jobs pull mainnet and
testnet facilitator history from Horizon so the charts have data within a minute or two.

The `traffic` job also runs once on start, so testnet has fresh **real** x402 and MPP payments
right away. It funds five testnet accounts with friendbot (an agent, an x402 merchant and
facilitator, an MPP merchant and fee payer) and registers them with the tracker. Then it pays
3 × x402 and 2 × MPP (sponsored pull and self-submitted push), prints each tx hash, and sends the
hashes to `POST /index/tx` so they show up on the dashboard within seconds instead of waiting for
the ingester. For more payments, run it again:

```bash
docker compose run --rm traffic
```

To skip it, use `docker compose up --build --scale traffic=0`.

> Docker was not available on the machine this was built on. Every service was run and tested
> natively (commands below), and CI builds every image and smoke-tests the API and dashboard
> containers on each push.

### Without Docker

Needs Python 3.12 + [uv](https://docs.astral.sh/uv/), Node 22, and a Postgres 16.

```bash
export DATABASE_URL=postgresql+psycopg://tracker@localhost:5432/tracker
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn tracker.api.main:app --port 8000          # API
NETWORK=testnet uv run python -m tracker.ingest           # ingester (one per network)
NETWORK=mainnet START_LEDGER=-720 BACKFILL_WORKERS=1 uv run python -m tracker.ingest
uv run python -m tracker.horizon_backfill --network mainnet --max-pages 30   # history
cd ../frontend && npm ci && API_URL=http://localhost:8000 npm run dev        # :3000
cd ../traffic && npm ci && ADMIN_TOKEN=dev-admin-token npm run traffic -- --x402 3 --mpp 2
```

## How it works

```
Stellar RPC getTransactions ──► ingester ──► classifier ──► Postgres ◄── FastAPI ◄── Next.js
Horizon /accounts/{facilitator}/transactions ──► horizon_backfill ──┘
```

- **Ingester** ([backend/tracker/ingest.py](backend/tracker/ingest.py)): backfills from a
  configurable start ledger with parallel chunks, then follows new ledgers. The cursor is stored in
  Postgres and only moves over fully processed ledgers, so a restart resumes where it stopped.
  Inserts are idempotent (`UNIQUE(network, tx_hash, op_index, leg)`). RPC calls retry with
  exponential backoff and jitter on 429/5xx/network errors.
- **Classifier** ([backend/tracker/classifier.py](backend/tracker/classifier.py)): pure functions
  over a decoded tx. It extracts payer, payee, token, amount, time and hash. The rules come from
  real transactions; see [docs/PAYMENT_FORMAT.md](docs/PAYMENT_FORMAT.md).
- **API** ([backend/tracker/api/main.py](backend/tracker/api/main.py)): `/stats/overview`,
  `/stats/timeseries?interval=hour|day`, `/merchants/top`, `/payers/top`, `/assets/breakdown`,
  `/payments/recent` (keyset pagination). Every endpoint filters by `network`, `protocol`, `since`
  and `until`. `GET/POST /registry` reads and writes the attribution registry, and `POST /index/tx`
  indexes given tx hashes immediately. Both POSTs need `X-Admin-Token`.
- **Dashboard** ([frontend/src/components](frontend/src/components)): headline stats, payments and
  USD volume over time (stacked by protocol), top merchants and top agents, asset breakdown, and a
  live recent-payments table with stellar.expert links. It has a testnet/mainnet toggle, time
  range and protocol filters, and an ingest live/catching-up indicator.

## What is detected, and what is not (read this)

On Stellar, an x402 payment and an MPP *charge* look **the same on-chain**. Both are one Soroban
`transfer(from, to, amount)` on a SEP-41 token. The payer signs only an auth entry, a
facilitator/fee payer submits the tx, and there is no memo or marker event. So:

| Payment | How we detect it | Reliability |
|---|---|---|
| x402 (`exact`) | sponsored single `transfer` whose submitter (fee-bump source or tx source) is a **known x402 facilitator** | reliable for registered facilitators |
| MPP charge, sponsored (pull) | same shape; submitter is a **known MPP fee payer**, or payee is a known MPP merchant | reliable for registered parties |
| MPP charge, push (agent self-submits) | plain `transfer` to a **registered MPP merchant** | only if the merchant is registered |
| MPP channel close | `close()` on a contract whose wasm hash is the MPP one-way-channel wasm | structural, no registry needed |
| Sponsored transfer, unknown submitter | the x402/MPP shape, but nobody we know | labelled **Unattributed**, never guessed |

The registry is seeded with facilitators and merchants we found settling real traffic (with
evidence) in [backend/tracker/registry_seed.py](backend/tracker/registry_seed.py). It can be
extended at runtime with `POST /registry`, which also relabels payments already stored.

## Finished vs. not

**Finished and running:** testnet and mainnet ingestion, the classifier, schema and migrations,
every API endpoint, the dashboard, the sample-traffic generator (real testnet x402 + MPP
payments), and 26 tests:
- 14 classifier tests on recorded real-transaction fixtures
- 7 ingestion/RPC integration tests against Postgres
- 5 API tests that load real transactions through `POST /index/tx` and check every endpoint,
  including pagination and relabeling

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs lint, type checks, a
migration/model drift check, the tests, the frontend build, and a Docker Compose build and smoke
test.

**Limits (not mocked, just not done):**
- **History.** Public RPC keeps about 7 days. Older data comes only from the Horizon backfill of
  *known* facilitator accounts. A full mainnet ledger scan works in code, but public RPC
  rate-limits it (429), so mainnet follows the head by default. Point `MAINNET_RPC_URL` at your
  own RPC to scan more.
- **Volume in USD** counts USD stablecoins only (USDC, USDT, PYUSD, …). Other tokens are shown in
  native units in the asset table and not converted.
- **MPP push payments** to unregistered merchants and **x402 via unknown facilitators** are not
  attributed (see the table above).
- **MPP channel opens and deposits** are not counted as payments; only the close settles value to
  the merchant.

## Example transactions

The "Made by" column says who sent each transaction:
- **this project:** payments our sample-traffic generator made with accounts we created (locally,
  or on the live server). They prove the generator works end to end.
- **third party, observed:** real payments by other people's agents and facilitators that the tracker
  detected on-chain. We cite them as detection examples; we did not make them.

| Kind | Network | Made by | Tx hash |
|---|---|---|---|
| x402, made by the live deployment's sample traffic | testnet | **this project** (server's own accounts) | [`b993c848…8fcb`](https://stellar.expert/explorer/testnet/tx/b993c848875308e51ec0373c59ab41610577cc65c5d0830a9d65737274608fcb) |
| MPP charge, sponsored pull, made by the live deployment | testnet | **this project** (server's own accounts) | [`87676d27…d25d`](https://stellar.expert/explorer/testnet/tx/87676d27b06fb2347fe8f76245864a4cc9ece254c0a7941623cf0cfde26bd25d) |
| x402, made by the traffic script | testnet | **this project** | [`2ebef0af…e400`](https://stellar.expert/explorer/testnet/tx/2ebef0af6906f8509db87b26688dea94732ad5d5770865ca32e6da4ccda5e400) |
| MPP charge, sponsored pull | testnet | **this project** | [`93dbce92…01d4`](https://stellar.expert/explorer/testnet/tx/93dbce920690f6b6873f67ac7431de26ac12cd6bbe13424da41ec82866b901d4) |
| MPP charge, push (agent self-submits) | testnet | **this project** | [`ebc7f200…0bde`](https://stellar.expert/explorer/testnet/tx/ebc7f200949ebc009875341459b82efcb53bba2d14f2342dd114e967ad8c0bde) |
| x402, fee-bumped by facilitator (0.01 USDC to the stellar.org demo) | testnet | third party, observed | [`4b3e28b8…10c4`](https://stellar.expert/explorer/testnet/tx/4b3e28b880452b10ec5336d87367999b68a2006763b0639c821ded7ed55d10c4) |
| x402, ADDRESS_V2 credentials | testnet | third party, observed | [`372ccb84…0c53`](https://stellar.expert/explorer/testnet/tx/372ccb8417f87df38d8ae29a92abe1f83043618fcd79976877620b5290e60c53) |
| x402, mainnet facilitator | mainnet | third party, observed | [`69b3856f…3c5a`](https://stellar.expert/explorer/public/tx/69b3856f03475661ee9c2de12fb089fb2f3a1d96eed374aedf4b562f04843c5a) |
| MPP channel close | testnet | third party, observed | [`85aa1dfb…d210`](https://stellar.expert/explorer/testnet/tx/85aa1dfb3f6f47ae0143fa8784bd90d9075edb7e48f0f4103a7caf0dfddbd210) |

Testnet is reset periodically, so old testnet hashes may disappear from explorers. The raw
transactions are kept as fixtures in [backend/tests/fixtures](backend/tests/fixtures).

## Deploying

**Backend** (any Docker host; we use Dokploy): deploy `docker-compose.prod.yml` from the repo. It
refuses to start without `ADMIN_TOKEN` and `POSTGRES_PASSWORD`; generate both, for example with
`openssl rand -hex 32`. Put a domain on service `api`, port 8000. No host ports are published.

**Frontend** (Vercel): import the repo with root directory `frontend` and set
- `API_URL`: the backend's base URL, used server-side by the `/api` proxy
- `NEXT_PUBLIC_API_URL`: the same URL, used for the API docs link

## Configuration

Copy [.env.example](.env.example) to `.env` if you want to change anything; it holds no secrets.
Every variable has a working default.

| Variable | Default | Meaning |
|---|---|---|
| `ADMIN_TOKEN` | `dev-admin-token` | protects `POST /registry`; **change it for a public deploy** |
| `TESTNET_RPC_URL` / `MAINNET_RPC_URL` | public SDF / sorobanrpc.com | Stellar RPC endpoints |
| `TESTNET_START_LEDGER` / `MAINNET_START_LEDGER` | `-17280` / `-720` | first ledger on an empty DB; ≤0 means relative to the head |
| `TESTNET_BACKFILL_WORKERS` / `MAINNET_BACKFILL_WORKERS` | `4` / `1` | parallel backfill chunks |
| `BACKFILL_MAX_PAGES` | `30` | Horizon pages (200 txs) per known facilitator account |
| `TRAFFIC_X402` / `TRAFFIC_MPP` | `3` / `2` | payments per sample-traffic run |

The API also reads `TESTNET_RPC_URL` / `MAINNET_RPC_URL` for `POST /index/tx`.

Backend-level variables (used directly when running natively): `DATABASE_URL`, `NETWORK`,
`RPC_URL`, `START_LEDGER`, `PAGE_LIMIT`, `POLL_INTERVAL_S`, `RPC_MAX_RETRIES`, `BACKFILL_WORKERS`,
`BACKFILL_CHUNK`, `API_CORS_ORIGINS`. See [backend/tracker/config.py](backend/tracker/config.py).

## Development

```bash
cd backend
uv run ruff check . && uv run ruff format --check . && uv run mypy tracker
TEST_DATABASE_URL=postgresql+psycopg://tracker@localhost:5432/tracker_test uv run pytest
cd ../frontend && npm run lint && npx tsc --noEmit
cd ../traffic && npm run typecheck
```

Without `TEST_DATABASE_URL`, the ingestion and API tests are skipped and the classifier tests
still run. To record a new fixture: `uv run python scripts/fetch_fixture.py testnet <tx_hash> <name>`.

Docs: [docs/PAYMENT_FORMAT.md](docs/PAYMENT_FORMAT.md) (research, on-chain format, evidence) and
[docs/PLAN.md](docs/PLAN.md) (architecture and schedule).

## License

[MIT](LICENSE)

## Stack choices

As requested: FastAPI + SQLAlchemy/Alembic + PostgreSQL, Next.js (App Router) + TypeScript +
Tailwind + Recharts, Docker Compose. Two additions, each with a reason:
- **Horizon** is used for history alongside RPC, because RPC retention is about 7 days.
- The traffic generator is **Node/TypeScript**, because the official x402 (`@x402/stellar`) and
  MPP (`@stellar/mpp`) client and server libraries are JS-only. It pins `@stellar/stellar-sdk`
  16.4.1: 15.x can't parse protocol-30 ledger headers, and 17.x breaks `@stellar/mpp` 0.7.1.
