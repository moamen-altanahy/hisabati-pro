# Case study: Hisabati Pro

**Live.** <https://hisabati-pro.vercel.app> · **Status.** <https://hisabati-pro.vercel.app/status> · **Guided demo.** <https://hisabati-pro.vercel.app/demo> ·
**Code.** <https://github.com/moamen-altanahy/hisabati-pro>

## The problem

A small trading business needs four answers from one place: who owes me, what do I owe, how much VAT do I collect and pay, and what is my real profit. A spreadsheet answers them by hand, and VAT quietly becomes part of revenue.

## What was built

An Arabic accounting app with customers and suppliers, sales and purchase invoices at 14% VAT in whole piastres, partial payments, a double-entry journal, a trial balance and profit figures. The invariant: every invoice, payment and expense posts a balanced entry, and profit never includes VAT.

## How it is put together

FastAPI on a Vercel Python function, PostgreSQL, one HTML page, CI on GitHub Actions. The detail is in `docs/ARCHITECTURE.md`, and every decision a reader would question is in
`docs/DECISIONS.md`.

## The hard parts, and what was done about them

1. **Rounding that would not reconcile.** Percentages on pounds produced half-piastre amounts that rounded differently in different reports. All money is integer piastres with half-up rounding in one place, and a test covers the .5 cases.
2. **A health route that did not exist.** The deployment answered 404 on /api/health, so nothing could check it. It now reports the database check and answers 503 when the database does not answer; the first build of it failed on the live URL with a name error that only the live check caught.
3. **Per-user isolation.** Every query is filtered by the signed-in user, and a test signs in as two users and asserts neither can read the other's invoices.

## Results, measured

The status page at `https://hisabati-pro.vercel.app/status` carries the live figures and the link to the run that produced
them: the test count and the coverage the runner printed, the last CI run, the measured p95 from the
load test, the health check, and the restore drill that compared row counts table by table.

## Seed data

A starter dataset a new account can load on demand, with the empty-account state as the default; invalid amounts and over-payment are covered by tests.

## What is deliberately not there

No user accounts on the three analysis apps: the data is a published register, and a login would add
personal data without adding anything a visitor needs. The rate limiter counts per warm serverless
instance, not globally, because a shared store is a dependency the free tier does not provide. There
are no managed database backups: the restore drill in CI plus a `pg_dump` export is the backup story,
and it is written down in `docs/RUNBOOK.md` rather than implied.
