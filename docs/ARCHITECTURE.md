# Architecture — Hisabati Pro

**Live.** <https://hisabati-pro.vercel.app> · **Status.** <https://hisabati-pro.vercel.app/status> ·
**Health.** <https://hisabati-pro.vercel.app/api/health> · **API docs.** <https://hisabati-pro.vercel.app/docs>

## Components

| Layer | Technology | Why |
| --- | --- | --- |
| API | FastAPI on a Vercel Python function | typed routes, OpenAPI for free, one deploy unit |
| Database | PostgreSQL when `DATABASE_URL` is set, SQLite locally | the reports are SQL aggregates; money is integer piastres |
| Frontend | one HTML page served by the API | no second deploy to keep in sync |
| Hosting | Vercel | the repository is the deployment |

## Request path

Browser → Vercel → `app/main.py` → PostgreSQL.

In order: request id and timing, security headers, session check on every data route, per-route rate
limits (a tighter one on login and register), the route, SQL. The production kit
(`app/portfolio_kit.py`) adds the JSON access log, `/status`, `/api/status`, the error sink and the
audit-log helper.

## Data model

`users`, `parties` (customers and suppliers), `invoices`, `payments`, `expenses`, `journal_entries`,
`journal_lines`, `sessions`. Money is integer piastres. Every invoice, payment and expense posts a
balanced journal entry; a trial balance is derived from the journal, never stored.

## Where the numbers on the status page come from

| Number | Source |
| --- | --- |
| test count | `junit.xml` from pytest, read by `scripts/status_report.py` |
| coverage | `coverage.json` from `coverage run -m pytest` |
| last CI run | `GITHUB_RUN_ID`, `GITHUB_SHA`, `GITHUB_REF_NAME` of the run that wrote `status.json` |
| response time | `scripts/load-test.mjs` (p95) and the live database round trip on `/api/status` |
| health | a live query on every `/api/health` call |
| errors | `error_events` rows in the last 24 hours |

## Known limits

- The rate limiter keeps its counters per warm instance, not globally.
- No managed database backups on the free tier: the restore drill in CI plus a `pg_dump` export is
  the backup story.
- Cold starts add about a second to the first request after idle.
