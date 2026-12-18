# Technical decisions — Hisabati Pro

## D-001 — The status numbers are a file written by CI
`scripts/status_report.py` reads the pytest junit file, the coverage report and the load result and
writes `status.json`; CI commits it back to `main` with `[skip ci]`. A number a person can type
drifts from the truth.

## D-002 — Health asks the database
`/api/health` runs a real query and answers 503 with the failing check. A process that is up while
the database is down is not healthy.

## D-003 — Error tracking is internal
The browser posts uncaught errors to `/api/errors`; the row keeps message, stack, url, user agent and
request id; the status page shows the 24-hour count. No third-party account, no data leaving the
deployment.

## D-004 — Money is integer piastres
Amounts are stored and computed in whole piastres with half-up rounding on VAT, so no float drift can
reach a trial balance.

## Limits of the free tier
- The rate limiter is per warm instance, not global.
- No managed Postgres backups: the restore drill plus a scheduled `pg_dump` is the story.
- Cold starts add about a second after idle.
