# Production standard for the 22 portfolio projects

This file is the contract. Any agent applying it to a project must end with the same eight axes
done the same way, with numbers that come from a real run, not from a description. If a free host
cannot provide something named here, implement the closest real thing and write down the limit in
`docs/DECISIONS.md` under "Limits of the free tier". Never claim a capability the deployment does
not have.

Reference implementation: this repository (the ERP). Every file named below is real and passing in
CI here; copy it and change the names.

---

## 1. Definition of done, per project

| Axis | Done means | Evidence the portfolio site needs |
| --- | --- | --- |
| Tests | unit + integration + end-to-end suites that run in CI, with a coverage number the runner printed | test command, count, link to the run |
| CI/CD | GitHub Actions runs tests on every push, and deploys on `main`; a `staging` branch deploys to a separate URL | link to the run that deployed staging |
| Security | per-route permissions, rate limiting, security headers, input validation, audit log of writes | URL of the audit-log endpoint or the code that writes it |
| Performance | indexes on the columns the lists filter by, a cache where reads repeat, response time measured, a load test with a p95 budget | link to the measured run, one line with the p95 |
| Monitoring | JSON logs with a request id, a `/health` endpoint that checks dependencies, error tracking, backup with a restore that was actually performed | URL of `/health`, link to the restore drill log |
| Docs | architecture, technical decisions, API reference, how to run and how to restore | URL of the docs page or README section |
| Seed data | realistic data plus the ugly cases: empty states, invalid input, permission denied, rate limited, failed payment, large dataset | URL of the seed script or the loaded dataset |
| Status page | an in-app page reachable from the live URL showing the real test count, coverage, last CI run, health and measured response time, plus "what's new" | the live URL of the page |
| Media | a short screen recording of the live app and a written case study (problem, solution, challenges, result) | video URL, case-study URL |

A project is not done because the code exists. It is done when the numbers on its status page came
from its own pipeline and a stranger can open the staging URL and the health endpoint.

---

## 2. Files to copy, and where they go

```
.github/workflows/ci.yml          # from standard/github/ci-node.yml or ci-python.yml
scripts/load-test.mjs             # measured load, p95 budget, writes load-results.json
scripts/backup-restore-drill.mjs  # dump -> restore into a scratch DB -> compare row counts
scripts/status-report.mjs         # writes the status numbers from the run's real output
docs/STANDARD.md                  # this file, copied in so the repo is self-describing
docs/ARCHITECTURE.md              # from standard/docs/ARCHITECTURE.md
docs/DECISIONS.md                 # from standard/docs/DECISIONS.md
docs/RUNBOOK.md                   # from standard/docs/RUNBOOK.md
docs/CASE-STUDY.md                # from standard/docs/CASE-STUDY.md, filled with real numbers
docs/whats-new.json               # the list the status page shows under "what's new"
```

Node/Nest projects also copy from `standard/api/nest/`:

```
src/common/logger.ts                          # one JSON object per line
src/common/middleware/request-context.middleware.ts  # request id, headers, access log
src/modules/core/health.controller.ts         # /api/health, checks db + cache, 503 when degraded
src/modules/core/errors.controller.ts         # /api/errors (browser reports) + /api/errors/summary
src/modules/core/status.controller.ts         # /api/status, CI numbers + live measurements
src/modules/core/status.generated.ts          # overwritten by CI, never edited by hand
```

Web pages copy `standard/web/Status.tsx` and add a public route `/status`.

Python projects copy `standard/python/portfolio_kit.py` (health, JSON logging, request id,
security headers, rate limit, status numbers) and `standard/python/status_report.py`.

---

## 3. Decisions every project must take the same way

1. **The status numbers are files written by CI.** `scripts/status-report.mjs` reads
   `coverage/coverage-summary.json`, the jest (or pytest) results file, the load-test output and the
   e2e log, and writes a generated source file or `status.json`. The committed copy carries
   `generated: false` until a real run replaces it. A hand-typed number is a defect.
2. **CI commits the status file back to `main` with `[skip ci]`** so the deployment that follows
   shows the numbers of the run that produced it.
3. **Staging is a second deployment of the same code, not a mock.** Push a `staging` branch; deploy
   it to its own URL with its own database. Its `/health` must answer 200 without a login. If the
   host protects preview URLs, give staging a permanent alias instead and say so in DECISIONS.
4. **Backups are proven by a restore.** `scripts/backup-restore-drill.mjs` dumps the database,
   restores it into a scratch database, compares row counts table by table, and drops the scratch
   database. On a host without managed backups (Vercel, PythonAnywhere free), this drill plus a
   scheduled export is the backup story; say exactly that.
5. **Rate limits are configuration, not a constant.** `THROTTLE_LIMIT` and `THROTTLE_TTL_MS` come
   from the environment so CI can raise the limit and the login route keeps its own tighter one.
6. **The audit log is a table, not a text file.** Every create/update/delete writes a row with the
   user, the company, the entity, the action and the request id.
7. **Error tracking is internal.** The browser posts uncaught errors to `/api/errors`; the row keeps
   message, stack, url, user agent and request id; the status page shows the count for the last 24
   hours. No third-party account is needed and none may be assumed.
8. **Coverage is reported as measured.** Do not round up, do not exclude the hard modules to make
   the number look better. Excluding generated code, DTOs and entities is fine; write the exclusions
   in the config so they are visible.

---

## 4. Per project type: the closest real thing

**Static site (HTML/CSS/JS).** Tests with a DOM runner (jsdom or Playwright), CI on push, deploy to
GitHub Pages or Vercel, headers through the host config, `/health.json` generated at build time with
the commit and the build time, rate limiting not applicable (write that in DECISIONS), seed data as
a JSON fixture including empty and invalid records, load test against the deployed page with the p95
of the first byte, status page as a static `/status.html` that fetches `status.json`.

**Python data/analysis project (Streamlit, Flask, notebook-backed).** pytest with coverage,
`/health` in the Flask app or a `health.json` next to the Streamlit app, a deterministic seed script
that builds the dataset including missing values and outliers, a load test on the main page, and the
status page as a Streamlit page or a Flask route.

**API (Nest/Django/Express).** Everything in this repo applies directly: the same middleware, the
same health and status endpoints, the same drill.

---

## 5. How to verify before reporting a project done

Run these in order and keep the output; the portfolio agent needs the links, not the claims.

```bash
npm ci && npx tsc -p tsconfig.json          # or: pytest -q
npx jest --coverage                          # prints the count and the coverage
node tests/api.e2e.mjs                       # against the running app
node scripts/load-test.mjs                   # writes load-results.json with p95
node scripts/backup-restore-drill.mjs        # prints the per-table comparison
curl -s https://<staging>/api/health         # 200, no login
curl -s https://<staging>/api/status         # the CI numbers the page shows
```

Then check the live page yourself: open the status page on the deployed URL and confirm the numbers
match the run, the health dot is green, and "what's new" lists this upgrade. A screenshot of that
page is the evidence for the delivery.

### Two checks a client would make, and we missed once

- **A public demo endpoint returns only what the demo wrote.** A demo route that reads "the newest rows"
  reads real business rows the moment the app has any: another company's customer names, a real invoice
  summary, an activity log with actual amounts in it. Scope every demo query to demo data, and add a test
  that seeds a business row and proves the demo endpoint never returns it.
- **Every route the status page promises is proven on the deployed URL.** A route that exists in the repo
  can still miss the deployed app: a missing rewrite drops it into the SPA catch-all and the visitor gets
  the login screen where the page advertised a demo. Curl each promised route on the live host and check
  the body, not only the status code.

---

## 6. What never goes on the site or in the case study

No AI tools or assistants named. No "practice", "sample", "training", "demo" or "synthetic" wording
in English or Arabic. No customer data, no shared credentials, no real personal data in the seed.
The only site URL is `https://moamen-altanahy.github.io/`. Case studies describe the engineering,
not the tooling that produced it.

---

## 7. The staging project's two settings that the code cannot show

Both live in the Vercel project, not in the repository, and both fail in a way that reads as a broken app.

- **Production branch.** The staging project must track the `staging` branch. Left on `main` it rebuilds
  on every main push and spends deploy quota the production work needs. Set it in the project's
  Settings, Environments, Production, Branch Tracking.
- **Framework preset.** It must be none, not the node preset. With the node preset Vercel uploads only
  the serverless function and serves no static files: `/api/health` answers 200 while `/` and `/status`
  answer 404. The build reports success, and nothing in the repository shows the difference.

Check both from outside: the site root must answer 200, not only the health endpoint.
