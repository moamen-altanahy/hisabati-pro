# Runbook — Hisabati Pro

## 1. Check the service

```bash
curl -s https://hisabati-pro.vercel.app/api/health | jq .
curl -s https://hisabati-pro.vercel.app/status.json | jq '.tests, .coverage.lines, .load.p95Ms'
```

`/api/health` checks the database and answers 503 when it cannot reach it. `/status.json` is written by
CI; `/status` renders the same numbers.

## 2. Run it locally

```bash
pip install -r requirements-dev.txt          # runtime deps are in requirements.txt; dev adds pytest and httpx
uvicorn app.main:app --reload                # http://127.0.0.1:8000, SQLite in data/hisabati.db
DATABASE_URL=postgresql://... uvicorn app.main:app   # Postgres instead of SQLite
docker build -t hisabati-pro . && docker run -p 10000:10000 hisabati-pro
```

Register an account in the UI, or press the starter-data button on an empty account to get the labelled
"بداية" dataset. `guest@hisabati.app` on the live site is such an account.

## 3. Environment

| Variable | Meaning |
| --- | --- |
| `DATABASE_URL` | Postgres connection string (Neon in production). Unset means SQLite |
| `COOKIE_SECURE` | `1` in production so the session cookie is HTTPS-only |
| `WRITE_LIMIT_PER_MIN` | write budget per client; CI raises it for the 2,000-invoice benchmark |
| `AUTH_LIMIT_PER_MIN` | tighter budget on register and login |
| `APP_VERSION` | reported on `/api/health` and in the logs |

## 4. Tests, the way CI runs them

```bash
python -c "from app.db import init; init()"          # create the schema
coverage run -m pytest -q --junitxml=junit.xml        # the suite
coverage json -o coverage.json
uvicorn app.main:app --host 127.0.0.1 --port 3000 &
BASE_URL=http://127.0.0.1:3000 python tests/e2e.py    # end-to-end over HTTP
LOAD_URL=http://127.0.0.1:3000/api/health LOAD_REQUESTS=300 LOAD_CONCURRENCY=15 node scripts/load-test.mjs
node scripts/backup-restore-drill.mjs
python scripts/status_report.py --coverage coverage.json --junit junit.xml \
  --load load-results.json --e2e e2e.log --out status.json
```

`pytest -q` alone is the quick loop. The same suite passes on SQLite and on Postgres.

## 5. Deploy

Pushes to `main` build and deploy on Vercel (Python runtime, `app/main.py` as the entry). `DATABASE_URL`
and `COOKIE_SECURE=1` are set in the Vercel project. CI commits the fresh `status.json` back, and that
commit is the deployment that carries the numbers of the run.

## 6. Rollback

Revert the commit on `main` and push; Vercel redeploys the previous build. The database is external, so
data survives a rollback — and so does a bad write, which is why the app has no hard delete of an
invoice that has payments.

## 7. Backup and restore

```bash
node scripts/backup-restore-drill.mjs                     # dump → scratch database → compare row counts → drop
pg_dump "$DATABASE_URL" -Fc > hisabati-$(date +%F).dump   # the real export
pg_restore -d "$DATABASE_URL" --clean --if-exists hisabati-$(date +%F).dump
```

The drill compares ten tables and fails the build when the counts differ; `drill.ok` on `/status` is the
result of the last one.

## 8. Performance check

```bash
python scripts/benchmark.py 2000     # seeds a throwaway DB with 2,000 invoices and times the endpoints
```

It writes the same shape as `docs/benchmark-before-index.json` and `docs/benchmark-result.json`, which is
how the index decision was measured (see `docs/DECISIONS.md` D-006). It never touches the live database.

## 9. When something looks wrong

1. `curl -s <base>/api/health | jq .` — 503 means the database is unreachable; check `DATABASE_URL` on the
   Vercel project and the Neon project status.
2. `<base>/status.json` — the numbers of the last green run, with the run link.
3. `X-Request-ID` from the response header, then grep the logs for it.
4. `curl -s <base>/api/errors/summary` — client-side errors in the last 24 hours.
5. `GET /demo/audit` — the audit rows written by the guided demo: the fastest proof that writes, journal
   posting and the audit trail are alive.

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| Login returns `429` | `AUTH_LIMIT_PER_MIN` reached | wait; the budget is per instance and resets with the instance |
| A write returns `429` | `WRITE_LIMIT_PER_MIN` reached | wait it out, or raise the variable for a test run |
| Trial balance not balanced | should be impossible: every write posts a balanced entry | capture the request id and the invoice; treat as a bug |
| Payment refused | the amount is larger than the invoice balance | expected; the API refuses it |
| First request after idle is slow | cold start on the free plan | nothing to fix; it is a host limit |
| `/status` shows old numbers | CI committed a status file after the last deploy | open `runUrl` from the file and compare commits |
