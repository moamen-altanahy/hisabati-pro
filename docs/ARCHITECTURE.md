# Architecture — Hisabati Pro (حساباتي برو)

**What it is.** An Arabic accounting app for a small trading business: customers and suppliers, sales
and purchase invoices with 14% VAT, full and partial payments, expenses, a double-entry journal, a
trial balance and the profit figures that follow from them. Every number on screen comes from the
database through the API; nothing is computed in the browser. A stranger can register an empty
account, create an invoice with VAT, pay part of it, and read the trial balance.

**Live.** https://hisabati-pro.vercel.app · **API docs.** https://hisabati-pro.vercel.app/docs ·
**Health.** https://hisabati-pro.vercel.app/api/health · **Status.** https://hisabati-pro.vercel.app/status ·
**Code.** https://github.com/moamen-altanahy/hisabati-pro

## Components

| Layer | Technology | Why |
| --- | --- | --- |
| API | FastAPI on Python 3.11 (`app/main.py`) | session auth, validation and OpenAPI in one place; the routes are the whole surface |
| Accounting rules | `app/accounting.py` | VAT maths in whole piastres, journal posting, trial balance and profit as functions over the database |
| Data | `app/db.py`: Postgres when `DATABASE_URL` is set, SQLite otherwise, `?` placeholders everywhere | one SQL dialect for two engines, no string-formatted SQL |
| UI | `static/index.html`, the original Hisabati Pro interface, now reading and writing through the API | the interface was already Arabic RTL; it became a client instead of a copy of the data |
| Hardening | `app/portfolio_kit.py`, `app/hardening.py`: request id, JSON logs, security headers, write and auth budgets, audit log, error sink | one place for what every route needs |
| Hosting | Vercel Python runtime; Neon Postgres; `COOKIE_SECURE=1` so the session cookie is HTTPS-only | the deployment is the repo; the database outlives a redeploy |

## Request path

1. Vercel → the FastAPI app.
2. The request id is taken from `X-Request-ID` or minted; it goes into the response header, the log
   line and every error body.
3. Security headers are set once; HSTS only in production.
4. The write budget (`WRITE_LIMIT_PER_MIN`) and the auth budget (`AUTH_LIMIT_PER_MIN`) count per client
   in a rolling window; a refused request answers `429`.
5. Session cookie → user id; every query is filtered by that user id, which is the tenancy boundary.
6. Route → `app/accounting.py` → `app/db.py`. A write that changes the books also writes an
   `audit_log` row with the actor and the request id.

## Data model

| Table | Carries |
| --- | --- |
| `users`, `sessions` | the account and the session cookie behind it |
| `parties` | customers and suppliers (`kind`) |
| `invoices` | sales and purchases: `type`, `net_cents`, `vat_cents`, due and paid amounts |
| `payments` | full or partial settlement of an invoice, in piastres |
| `expenses` | operating expenses with a category |
| `journal_entries`, `journal_lines` | the double-entry book: `account_code`, `debit_cents`, `credit_cents` |
| `audit_log` | who wrote what, with the request id |
| `error_events` | browser and server errors |

Money is stored as integer piastres (`*_cents`), never floats: VAT at 14% is computed in piastres with
half-up rounding, so an invoice total is exact and the trial balance closes. Chart of accounts: 1010
cash, 1020 receivables, 1030 input VAT, 2010 payables, 2020 output VAT, 4010 sales, 5010 purchases,
5020 operating expenses. Invariants: every invoice, payment and expense posts a balanced entry; a
payment larger than the balance is refused; a user sees only their own rows (a test reads another
user's invoice and expects a refusal).

## Routes

- `POST /api/register`, `POST /api/login`, `POST /api/logout`, `GET /api/me`
- `GET|POST /api/parties`, `DELETE /api/parties/{id}`
- `GET|POST /api/invoices`, `DELETE /api/invoices/{id}`, `POST /api/invoices/{id}/payments`
- `GET|POST /api/expenses`, `DELETE /api/expenses/{id}`
- `GET /api/journal`, `GET /api/trial-balance`, `GET /api/summary`
- `POST /api/starter-data` (loads the labelled "بداية" data into an empty account only)
- `GET /` the app, `GET /api/health`, `GET /status`, `POST /api/errors`, `GET /api/errors/summary`
- guided demo: `GET /demo`, `GET /demo/refuse`, `POST /demo/write`, `GET /demo/audit`, `GET /demo/limited`

## Where the numbers on the status page come from

CI starts Postgres 16, initialises the schema (`from app.db import init; init()`), runs
`coverage run -m pytest -q --junitxml=junit.xml`, starts uvicorn, runs the end-to-end script, the load
test and the backup/restore drill, and `scripts/status_report.py` writes `status.json` from those
outputs. The app serves it at `/status.json` and renders it at `/status`; CI commits it back to `main`.

The latency figures in `docs/benchmark-*.json` come from `scripts/benchmark.py`, which seeds a
throwaway database with 2,000 invoices and times the endpoints over HTTP. They are a before/after pair
of the same workload, not a claim about the live host.

## Known limits

- No staging deployment with its own database; the workflow accepts a `staging` branch, the docs do not
  claim a staging URL.
- The rate limiter counts in process memory, so each serverless instance has its own budget. The README
  records a live check: 75 rapid writes from one session returned 60 × `201` and 15 × `429`.
- Cold start on the free plan makes the first request after idle time slow.
- `seed@hisabati.example` on the live site holds the starter data, labelled as such in the app; a new
  account starts empty. `scripts/seed.py` creates that account and loads the same set, and
  `GET /api/demo/sample` (also `GET /api/sample`) answers with its rows and no token.
