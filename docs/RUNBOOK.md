# Runbook — Hisabati Pro

## Check the service
```bash
curl -s https://hisabati-pro.vercel.app/api/health | jq .
curl -s https://hisabati-pro.vercel.app/api/status | jq '.live'
```

## Run it locally
```bash
export DATABASE_URL=postgresql://user:pass@host:5432/db   # or leave it unset for SQLite
python -m pip install -r requirements.txt
uvicorn app.main:app --port 3000
```

## Run the tests the way CI does
```bash
coverage run -m pytest -q --junitxml=junit.xml && coverage json -o coverage.json
BASE_URL=http://127.0.0.1:3000 python tests/e2e.py
node scripts/load-test.mjs
node scripts/backup-restore-drill.mjs
```

## Deploy
`main` deploys to production; the tests must pass first. After a deploy, open `/status` and confirm
the numbers match the run.

## Backup and restore
```bash
pg_dump "$DATABASE_URL" -Fc -f backup-$(date +%F).dump
node scripts/backup-restore-drill.mjs
pg_restore --clean --no-owner -d "$DATABASE_URL" backup-YYYY-MM-DD.dump
```

## When something is wrong
| Symptom | First check | Then |
| --- | --- | --- |
| `/api/health` returns 503 | the `checks.db` object | is `DATABASE_URL` reachable? |
| the status page shows old numbers | the last run on `main` | did the `[skip ci]` commit land? re-run the workflow |
| 429 on normal use | `WRITE_LIMIT_PER_MIN` / `AUTH_LIMIT_PER_MIN` | raise it, or wait for the window |
| slow responses | the access log's `ms`, the load test p95 | missing index, or a cold start |
