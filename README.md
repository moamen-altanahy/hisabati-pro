# Hisabati Pro (حساباتي برو)

Arabic accounting app for a small trading business: sales and purchase invoices with 14% VAT, payments, a double-entry journal, a trial balance, and profit figures. Every number on screen is computed from a database through an API.

- Live app: https://hisabati-pro.vercel.app
- API docs (Swagger/OpenAPI): https://hisabati-pro.vercel.app/docs
- This repository is the deploy source for the live app. It contains no secrets; configuration comes from environment variables (see `.env.example`).

This project shows a full stack in one place. It is not certified accounting software. The live app runs on free hosting, so it can be slow on the first request after idle time.

## Live deployment

- Hosted on Vercel (Python runtime, FastAPI picked up from `app/main.py`), data in Neon Postgres, set through the `DATABASE_URL` environment variable. `COOKIE_SECURE=1` is set so the session cookie is HTTPS-only.
- Checked against the live URL: `/docs` renders, register and login work, a customer, invoice, payment and expense can be created and are read back, the trial balance is balanced, and the data is still there after a redeploy.
- Rate limit checked live: 75 rapid writes from one session returned 60 x `201` and 15 x `429` (`{"error":"rate_limited"}`).
- Limits to know about: the rate limiter keeps its counters in memory, so on a serverless host each instance counts on its own. The first request after idle time is slow (cold start).
- The `guest@hisabati.app` account on the live site holds starter data, and the app shows a note saying so. Anyone can register their own empty account.

## The problem

A small shop owner keeps invoices in a spreadsheet. VAT is calculated by hand, "who still owes me money" needs a manual filter, and profit is a guess because VAT gets mixed into revenue. Hisabati Pro answers four questions from one source of truth:

1. Who owes me, and how much? (receivables per customer and per invoice)
2. What do I owe suppliers?
3. How much VAT do I collect and pay, and what is due?
4. What is my real profit, excluding VAT?

## What it does

- Register and log in. Each user only sees their own data (every query is filtered by user id; covered by a test).
- Customers and suppliers, sales and purchase invoices, VAT at 14% computed in whole piastres with half-up rounding.
- Record full or partial payments. A payment larger than the balance is rejected.
- Every invoice, payment and expense posts a balanced journal entry. A trial balance is built from the journal and shows whether debits equal credits.
- Dashboard: revenue, expenses, net profit, cash, monthly chart, open dues. Reports: income statement, VAT due, trial balance.
- CSV and JSON export. Optional starter data (labelled "بداية") loads only into an empty account. A new account starts empty.

## Architecture

![Architecture](docs/architecture.png)

- `static/index.html`: single-page UI (the original Hisabati Pro interface, now reading and writing through the API).
- `app/main.py`: FastAPI routes, auth, validation, rate limit, OpenAPI examples.
- `app/accounting.py`: VAT maths, journal posting, trial balance, profit figures.
- `app/db.py`: SQLite for local development, Postgres when `DATABASE_URL` is set. All SQL uses `?` parameters, no string formatting.

## Data model

```mermaid
erDiagram
  users ||--o{ parties : owns
  users ||--o{ invoices : owns
  users ||--o{ expenses : owns
  users ||--o{ journal_entries : owns
  parties ||--o{ invoices : "billed to"
  invoices ||--o{ payments : "settled by"
  journal_entries ||--|{ journal_lines : has
  users { int id string email string pw_hash string salt }
  parties { int id string name string kind string phone }
  invoices { int id string number string type int party_id string date int net_cents int vat_cents }
  payments { int id int invoice_id string date int amount_cents }
  expenses { int id string date string category int amount_cents }
  journal_entries { int id string date string memo string ref_type int ref_id }
  journal_lines { int id int entry_id string account_code int debit_cents int credit_cents }
```

Money is stored as integer piastres (`*_cents`). Posting rules (chart of accounts: 1010 cash, 1020 receivables, 1030 input VAT, 2010 payables, 2020 output VAT, 4010 sales, 5010 purchases, 5020 operating expenses):

| Event | Debit | Credit |
|---|---|---|
| Sale invoice | 1020 total | 4010 net, 2020 VAT |
| Purchase invoice | 5010 net, 1030 VAT | 2010 total |
| Customer payment | 1010 | 1020 |
| Supplier payment | 2010 | 1010 |
| Operating expense | 5020 | 1010 |

Net profit = 4010 − 5010 − 5020. VAT is a pass-through and is never part of profit.

## API

Interactive docs at `/docs` (OpenAPI JSON at `/openapi.json`). Each route lists its parameters, an example response, and the error shapes.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/register`, `/api/login`, `/api/logout` | session cookie auth |
| GET | `/api/me` | current user |
| GET, POST | `/api/parties` | customers and suppliers with balances |
| GET, POST | `/api/invoices` | list, create (posts journal entry) |
| DELETE | `/api/invoices/{id}` | delete invoice, its payments and entries |
| POST | `/api/invoices/{id}/payments` | record a payment |
| GET, POST | `/api/expenses`, DELETE `/api/expenses/{id}` | operating expenses |
| GET | `/api/journal`, `/api/trial-balance`, `/api/summary` | books and figures |
| POST | `/api/starter-data` | optional labelled starter data, empty accounts only |

Errors are always JSON: `{"error": "validation_error", "message": "...", "details": [{"field": "...", "message": "..."}]}`. Write endpoints are rate limited (60 writes per minute per session, 10 login or register attempts per minute per IP) and return `429` with `Retry-After`.

## Run it

```bash
pip install -r requirements-dev.txt   # runtime deps are in requirements.txt; dev adds pytest and httpx
uvicorn app.main:app --reload          # http://127.0.0.1:8000  (SQLite in data/hisabati.db)
pytest -q                               # 17 tests
DATABASE_URL=postgresql://... uvicorn app.main:app   # Postgres instead of SQLite
docker build -t hisabati-pro . && docker run -p 10000:10000 hisabati-pro
```

Tests cover the VAT maths (rounding at the piastre), the double-entry books (trial balance always balanced), validation, per-user isolation, rate limiting, SQL injection strings stored as plain text, and the OpenAPI docs. The same suite passes on SQLite and on Postgres.

## Odoo integration

Posted customer invoices and their journal entries can come from a running Odoo 18 instance
instead of being typed in. The sync reads Odoo's `account.move` and `account.move.line` over
JSON-RPC, maps the account types onto this app's chart, posts the journal entry from Odoo's own
lines rather than recomputing it, and links each Odoo move once, so running it again creates
nothing.

```bash
ODOO_URL=https://your-odoo ODOO_DB=odoo ODOO_LOGIN=admin ODOO_PASSWORD=... \
  python -m app.odoo_sync --email you@example.com [--since 2026-12-01] [--force]
```

It prints a report of the same shape the tests assert on:
`{"seen": n, "created": n, "skipped": n, "errors": [...]}`, so a second run reports every invoice
as skipped rather than importing it twice. Without the four `ODOO_*` variables it stops with a
clear message instead of pretending it synced.

Recorded run: [`docs/odoo-sync (2).mp4`](<docs/odoo-sync (2).mp4>) - a real sync against a local Odoo 18 with the Egyptian chart (`l10n_eg`), test data only.

The integration is tested against a real Odoo 18 Community instance: the `odoo` workflow starts
the official `odoo:18.0` image on a Postgres service and runs `pytest -m odoo`, so the tests
exercise Odoo's API rather than a stub. A local run without `ODOO_*` skips them.

## Measured performance

`scripts/benchmark.py` seeds a throwaway database with 2,000 invoices (half of them with a payment), starts the server, and times real HTTP requests (60 requests each, 20 for the journal). Environment: one CPU core, SQLite, client on the same machine, so there is no network time. Raw output is in `docs/benchmark-run1.json` and `docs/benchmark-run2.json`.

| Request (2,000 invoices) | Median | 95th percentile |
|---|---|---|
| `GET /api/trial-balance` | 3.4 ms | 3.5 to 3.6 ms |
| `GET /api/invoices` (all 2,000, with paid and due) | 36 ms | 38 to 42 ms |
| `GET /api/summary` (profit, monthly, dues) | 41 ms | 52 ms |
| `GET /api/journal` (4,000+ entries with lines) | 78 to 83 ms | 89 to 93 ms |
| `POST /api/invoices` (insert + journal entry) | 3.5 to 14.5 ms | 5 to 22 ms |

A first run before adding an index on `payments(invoice_id)` and replacing a per-row subquery with a join measured `GET /api/invoices` at 95 ms and `GET /api/summary` at 102 ms (`docs/benchmark-before-index.json`). The trial balance stayed balanced after all 3,000+ writes. The benchmark also found a real bug in the first version (SQLite connection used across threads), which is fixed and has no test of its own yet.

## Screenshots

| | |
|---|---|
| ![dashboard](docs/screenshots/06-dashboard.png) | ![invoices](docs/screenshots/04-invoices-partial.png) |
| ![journal](docs/screenshots/05-journal.png) | ![trial balance](docs/screenshots/07-trial-balance.png) |
| ![invoice form](docs/screenshots/03-invoice-form.png) | ![api docs](docs/screenshots/08-api-docs.png) |

## Where this came from

The interface comes from the earlier single-file version, kept in `docs/original-hisabati-pro-downloadable.html`, where all data was hardcoded starter invoices held in the browser. This version keeps that UI and replaces the data layer.

## What I would do next

- Fix the journal endpoint, which runs one query per entry. A single join would cut the 80 ms.
- Add edit and void for invoices (today there is delete only) with an audit trail instead of hard deletes.
- Add password reset by email and email verification. Registration is open and unverified.
- Move sessions from a table to signed tokens with expiry cleanup, and add CSRF protection if the app is ever served on more than one origin.
- Date-range filters on reports, and a per-month VAT return view.
- Persistent rate-limit counters (they are in memory, so they reset on restart and are per instance).
- Automated browser test of the invoice flow (today the UI is checked by a scripted browser run, `scripts/guest_run.py`, not by assertions).

## Deployment

Pushes to `main` build and deploy to production on Vercel automatically.
