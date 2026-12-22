# Technical decisions — Hisabati Pro

Format: what was chosen, what was rejected, why, and what it costs. The file that carries each decision
is named so the reader can check it.

## D-001 — Money is integer piastres, and VAT rounds half-up once

**Chosen.** Every amount is stored as `*_cents` (integer piastres); VAT at 14% is computed in piastres
with half-up rounding in `app/accounting.py`.
**Rejected.** Floats, or decimal strings formatted on the way in and out.
**Why.** A float sum of many invoice lines does not equal the invoice total, and the trial balance then
disagrees with the invoices by a piastre nobody can find. Integers make the arithmetic exact.
**Cost.** Every boundary (JSON, CSV export, the UI) converts, and a new field is a new `*_cents` column
rather than a number.

## D-002 — The journal is the source of truth, the trial balance is derived

**Chosen.** Invoices, payments and expenses each post a balanced entry into `journal_entries` /
`journal_lines`; the trial balance, income statement and profit figures are computed from those lines
when they are asked for.
**Rejected.** Keeping running totals per account, or computing the reports from the invoice tables.
**Why.** One place records what happened. If a report disagrees with the journal, the report is wrong by
definition, which makes debugging a comparison instead of an investigation.
**Cost.** Reads do more work, and every new kind of write has to post entries rather than just save a row.

## D-003 — Sessions in a table, not JWT

**Chosen.** Login writes a `sessions` row and sets an HttpOnly cookie (`COOKIE_SECURE=1` in production);
logout deletes the row.
**Rejected.** A signed JWT with no server-side state.
**Why.** Logout that actually ends the session, and no token sitting in browser storage where a script
can read it.
**Cost.** One table and one query per request, and a session store that has to be cleaned up.

## D-004 — Starter data loads only into an empty account, and it is labelled

**Chosen.** `POST /api/starter-data` fills an account that has no invoices yet, and the app shows a note
that the data is starter data; `guest@hisabati.app` on the live site is such an account.
**Rejected.** Seeding demo numbers into every new account.
**Why.** A visitor has to be able to tell whose numbers they are looking at. An empty account that stays
empty is the honest default; a filled one says why.
**Cost.** A new user sees an empty app until they create something or press the starter button.

## D-005 — Two rate budgets from the environment

**Chosen.** `WRITE_LIMIT_PER_MIN` for writes and a tighter `AUTH_LIMIT_PER_MIN` for register and login,
both in a rolling window in `app/hardening.py`.
**Rejected.** A single global limit, or a Redis counter.
**Why.** CI has to raise the limit to seed 2,000 invoices for the benchmark, while login has to stay
tight in every environment. One number cannot do both.
**Cost.** The counters live in process memory, so each serverless instance has its own budget; the README
records the live check (75 rapid writes → 60 × `201`, 15 × `429`).

## D-006 — Indexes were added after measuring, and the measurement is kept in the repo

**Chosen.** `scripts/benchmark.py` seeds a throwaway database with 2,000 invoices and times the
endpoints; `docs/benchmark-before-index.json` and `docs/benchmark-result.json` are the two runs, and the
indexes on `invoices(user_id)`, `journal_entries(user_id)`, `journal_lines(entry_id)`, `payments(invoice_id)`
and `parties(user_id)` are in `app/db.py`.
**Rejected.** Adding indexes "because they help", with no number attached.
**Why.** The list endpoints scan by user; without the index the p95 of `GET /api/invoices` was 107.0 ms
and of `GET /api/summary` 109.3 ms on 2,000 invoices. With it: 39.2 ms and 55.3 ms.
**Cost.** The write path pays a little for each index. The write measurement moved between runs
(`POST /api/invoices` p95 4.1 ms, 5.2 ms and 17.5 ms in the three files), so it is not claimed as a
stable before/after figure; only the read improvement is.

## D-007 — The UI is the original page talking to the API

**Chosen.** `static/index.html` keeps the existing Arabic RTL design and calls the API for everything.
**Rejected.** A framework rewrite of the interface.
**Why.** The interface was not the problem; the data being computed in the browser was. Keeping the page
keeps one deploy unit and the design the user already knows.
**Cost.** The page is one large file with hand-written fetch calls, which is harder to extend than
components would be.

## D-008 — The status numbers are a file CI writes

**Chosen.** `scripts/status_report.py` reads the pytest results, the coverage summary, the load test and
the restore drill, and writes `status.json`; `/status` renders it and `/status.json` serves it.
**Rejected.** Numbers typed into the page.
**Why.** The page has to describe the run that produced the deployment, with a link to that run.
**Cost.** CI needs write permission to commit the file back.

## D-006 — search_path stays at the server default

**Chosen:** connect to Postgres without a startup `options` parameter.
**Rejected:** pinning `search_path=public` through `options="-c search_path=public"`.
**Why:** the deployed database is Neon through its PgBouncer pooler, which rejects a `search_path`
startup parameter outright ("unsupported startup parameter in options: search_path"). The pin would
have turned every health check and every query into a connection error on the live deployment, and a
session-level `SET` instead would leak onto other clients' pooled connections. The schema is owned by
the app and there is no second schema to shadow `public`, so the default is the safer setting here.
Found by running the integration suite against the staging database, not by reading the code.

## Limits of the free tier

- No staging deployment with its own database.
- In-process rate budgets, as in D-005.
- Cold starts on the free plan.
- Free Neon Postgres has no managed backup; the restore drill in CI plus a `pg_dump` is the story.


## Security

What protects an account, and where a reader can see it working. Everything below is enforced in
`app/main.py` and `app/hardening.py` and can be checked on the live deployment without an account.

**One account cannot read another's rows.** Every query on invoices, payments, expenses, parties and
the journal carries `user_id = ?` from the session, not from the request body. `tests/test_security.py`
signs in as two accounts and expects the second one's read to come back empty or refused.

**The published demo account is read-only.** The portfolio homepage prints
`guest@hisabati.app` so a reviewer can look at the books without registering. That account could write,
and a visitor's added invoice (id 15) was then deleted again, on the same data every later visitor
sees. Writes from it are now refused before they reach the database:

```
POST https://hisabati-pro.vercel.app/api/invoices      (signed in as the guest)
403  {"error": "read_only_demo",
      "message": "حساب العرض المشترك للقراءة فقط …",
      "message_en": "The shared demo account is read-only, so every visitor sees the same books. …",
      "hint": "POST /api/register", "request_id": "…"}
     X-Demo-Read-Only: 1
```

Reads are untouched: `/api/invoices`, `/api/summary`, `/api/journal`, `/api/trial-balance` and the
rest answer the guest normally. The refusal is a 403 with a reason and a request id rather than a
broken page, and the app shows a banner saying the account is read-only with the way out: create an
account. The account list is the `GUEST_EMAILS` environment variable, so publishing a second demo
login is a setting, not a code change. `tests/test_read_only_guest.py` holds all of it: the guest can
read everything, every write route answers 403 `read_only_demo` with a request id, and an ordinary
account still creates and deletes.

**Rate limits.** Sign-in and registration are limited per IP (`AUTH_LIMIT_PER_MIN`, 10 by default) and
writes per session (`WRITE_LIMIT_PER_MIN`, 60). Over the budget the answer is `429` with a
`Retry-After` header, not a slow crawl.

**Headers on every response.** `content-security-policy` (no inline script from anywhere but this
origin and jsDelivr, `frame-ancestors 'none'`), `strict-transport-security`,
`x-content-type-options: nosniff`, `x-frame-options: DENY`, `referrer-policy: no-referrer`,
`permissions-policy` with geolocation, microphone and camera off. `tests/test_security_headers.py`
checks them.

**Every request has an id, every error carries it.** `X-Request-Id` on the response, and the same id
inside the error body, so a refusal can be matched to a log line. The audit log records each write
with the actor, the record, the request id and the IP.
