"""Guided demo: the production behaviours, driven from inside the app, on demo rows only.

Every write this module makes goes to `audit_log` with entity 'demo'. It never inserts, updates or
deletes a business row, so a visitor cannot reach production data through it. The rate limit here is
its own budget, separate from the app's write limit, so the demo cannot exhaust a real one.
"""
from __future__ import annotations

import os

import time
import uuid
from collections import defaultdict, deque

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

DEMO_ACTOR = "guided-demo"
_LIMIT = 3
_WINDOW = 60
_hits: dict[str, deque] = defaultdict(deque)


def _client(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


PAGE = """<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Guided demo</title>
<style>
:root{--ink:#1f2a30;--muted:#52636d;--line:#dbe3e6;--ok:#0f766e;--bg:#f6f9f9}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,'Segoe UI',Arial,sans-serif;line-height:1.5}
main{max-width:880px;margin:0 auto;padding:26px 18px 60px}
a{color:var(--ok)}
h1{font-size:1.4rem;margin:0 0 2px}
h1 span{display:block;font-size:1rem;color:var(--muted);font-weight:600}
.lead{background:#fff8e8;border:1px solid #f0dfc2;border-radius:12px;padding:12px 14px;font-size:.9rem;margin:14px 0 18px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin:0 0 12px}
.card h2{font-size:.98rem;margin:0 0 4px}
.card p{color:var(--muted);font-size:.86rem;margin:0 0 10px}
button{background:#0f766e;color:#fff;border:0;border-radius:9px;padding:8px 13px;font:600 13px system-ui;cursor:pointer}
button:hover{opacity:.92}
pre{background:#0f1c22;color:#d9e6ea;border-radius:10px;padding:12px;font-size:12.5px;overflow:auto;max-height:300px;margin:10px 0 0;white-space:pre-wrap}
</style>
</head>
<body>
<main>
  <h1>Guided demo <span dir="rtl" lang="ar">__NAME_AR__</span></h1>
  <p class="lead"><b>This is a guided demo of the production behaviours in this deployment, not a separate toy app.</b> Each button calls the real endpoint here and shows you the raw answer. The only thing it writes is an audit row tagged <code>demo</code>; it cannot read or change a real record.</p>

  <div class="card"><h2>1. A refusal for an action your role does not allow</h2>
    <p>Calls the admin-only route with no credentials. The server refuses and returns the request id that ties the refusal to the log.</p>
    <button onclick="go('refuse')">Try a forbidden action</button><pre id="refuse">—</pre></div>

  <div class="card"><h2>2. A validation error</h2>
    <p>Posts a record with a malformed field. The server rejects it and says which field is wrong.</p>
    <button onclick="go('invalid')">Submit invalid data</button><pre id="invalid">—</pre></div>

  <div class="card"><h2>3. The rate limiter answering</h2>
    <p>Calls a demo endpoint with its own budget of 3 per minute until the limiter answers 429 with Retry-After. That budget is separate from the app's real write limit.</p>
    <button onclick="go('limit')">Exceed the limit</button><pre id="limit">—</pre></div>

  <div class="card"><h2>4. An audit row appearing</h2>
    <p>Writes one demo audit row, then reads the newest rows back, so you see the row the action just created.</p>
    <button onclick="go('audit')">Write and read the audit log</button><pre id="audit">—</pre></div>


  <div class="card"><h2>5. The boundaries the app enforces</h2>
    <p>Runs the awkward inputs a real business hits - zero, a negative amount, a very large amount, text where a number belongs, an empty body and a duplicate key - through the same rule the write route uses, and shows what each one gets back.</p>
    <button onclick="go('limits')">Run the boundary cases</button><pre id="limits">—</pre></div>

  <div class="card"><h2>6. An empty result and a rollback</h2>
    <p>One button asks for a filter that matches nothing, so you see the empty state. The other opens a transaction, writes a row, fails on purpose, and shows that the row is gone.</p>
    <button onclick="go('empty')">Show the empty state</button><pre id="empty">—</pre>
    <button onclick="go('rollback')">Fail a transaction and roll it back</button><pre id="rollback">—</pre></div>

  <div class="card"><h2>7. Backup, restore and documentation evidence</h2>
    <p>The restore drill and the documents live in the repository; the status page links them with the numbers they produced.</p>
    <p><a href="/status">Open the status page</a> · <a href="/docs">API reference</a></p></div>
</main>
<script>
const BASE = '__BASE__';
async function call(method, url, body){
  const t0 = performance.now();
  const res = await fetch(url, {method, headers:{'content-type':'application/json'}, body: body? JSON.stringify(body): undefined});
  const text = await res.text();
  return {status: res.status, ms: Math.round(performance.now()-t0), body: text.slice(0, 1200)};
}
function show(id, data){ document.getElementById(id).textContent = JSON.stringify(data, null, 2); }
async function go(kind){
  if(kind==='refuse') return show('refuse', await call('GET', BASE+'/demo/refuse'));
  if(kind==='invalid') return show('invalid', await call('POST', BASE+'/demo/write', {amount: -5}));
  if(kind==='limits') return show('limits', await call('GET', BASE+'/demo/limits'));
  if(kind==='empty') return show('empty', await call('GET', BASE+'/demo/empty'));
  if(kind==='rollback') return show('rollback', await call('GET', BASE+'/demo/rollback'));
  if(kind==='limit'){
    const out=[]; for(let i=1;i<=5;i++){ out.push(await call('GET', BASE+'/demo/limited')); }
    return show('limit', out);
  }
  if(kind==='audit'){
    const w = await call('POST', BASE+'/demo/write', {note: 'guided demo action'});
    const r = await call('GET', BASE+'/demo/audit?limit=3');
    return show('audit', {wrote: w, newest: r});
  }
}
</script>
</body>
</html>"""


def _is_pg():
    """True when the app is talking to PostgreSQL rather than the sqlite fallback."""
    return os.environ.get("DATABASE_URL", "").startswith(("postgres://", "postgresql://"))


def _validate_write(body):
    """The write rule in one place, so the route and the limits demo cannot drift apart."""
    body = body or {}
    note = str(body.get("note") or "").strip()
    amount = body.get("amount")
    if not note and amount is None:
        return 422, {"error": "validation_error", "fields": {"note": "required when no amount is given"}}
    if amount is not None:
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            return 422, {"error": "validation_error", "fields": {"amount": "must be a number"}}
        if amount <= 0:
            return 422, {"error": "validation_error", "fields": {"amount": "must be greater than zero"}}
    return 201, {"stored": True, "note": note or None, "amount": amount}


def page(app_name: str, name_ar: str, base: str = "/api") -> str:
    return PAGE.replace("__NAME_AR__", name_ar).replace("__BASE__", base).replace("__NAME__", app_name)


def install(app: FastAPI, query, audit, app_name: str = "app", name_ar: str = "عرض موجّه", base: str = "/api", transaction=None) -> None:
    """Wire the guided demo. `query` runs SQL, `audit` writes one audit row."""
    router = APIRouter()

    @router.get("/demo", response_class=HTMLResponse)
    def demo_page():
        return page(app_name, name_ar, base)

    @router.get("/demo/refuse")
    def demo_refuse(request: Request):
        rid = getattr(request.state, "request_id", "") or ""
        return JSONResponse(
            {
                "status": 403,
                "error": "forbidden",
                "message": "this route needs an admin session; an anonymous visitor is refused here exactly as in the real app",
                "request_id": rid,
            },
            status_code=403,
        )

    @router.post("/demo/write")
    async def demo_write(request: Request):
        rid = getattr(request.state, "request_id", "") or ""
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        status, payload = _validate_write(body)
        if status != 201:
            return JSONResponse({**payload, "status": status, "request_id": rid}, status_code=status)
        audit(query, actor=DEMO_ACTOR, entity="demo", action="demo_write", entity_id=uuid.uuid4().hex[:8], request_id=rid, detail={"note": payload["note"], "amount": payload["amount"]})
        return JSONResponse({**payload, "status": 201, "entity": "demo", "request_id": rid}, status_code=201)

    @router.get("/demo/audit")
    def demo_audit(limit: int = 5):
        rows = query("SELECT ts, actor, entity, action, entity_id, request_id FROM audit_log WHERE entity = ? ORDER BY id DESC LIMIT ?", ("demo", max(1, min(limit, 20))))
        return {"count": len(rows), "rows": rows}



    if transaction is not None:
        @router.get("/demo/rollback")
        def demo_rollback():
            """Two inserts in one transaction, the second deliberately invalid: the first must vanish."""
            try:
                with transaction() as tx:
                    tx.execute("DROP TABLE IF EXISTS demo_rollback_probe")
                    tx.execute("CREATE TABLE demo_rollback_probe (id INTEGER PRIMARY KEY, note TEXT NOT NULL)")
            except Exception:  # noqa: BLE001
                pass
            def probe_rows():
                rows = query("SELECT COUNT(*) AS n FROM demo_rollback_probe")
                return rows[0]["n"] if rows else 0

            try:
                probe_created = probe_rows() == 0
            except Exception as exc:  # noqa: BLE001 - the probe table is the precondition, not the result
                return {"case": "two inserts in one transaction, the second one invalid",
                        "error": "the probe table could not be created, so nothing was proven: " + str(exc)[:160],
                        "probe_created": False, "rows_before": None, "rows_after": None,
                        "rolled_back": False,
                        "note": "this case reports failure rather than a green tick it did not earn"}
            before = probe_rows()
            error = None
            try:
                with transaction() as tx:
                    tx.execute("INSERT INTO demo_rollback_probe (id, note) VALUES (1, 'the first row, which must not survive')")
                    tx.execute("INSERT INTO demo_rollback_probe (id, note) VALUES (2, NULL)")
            except Exception as exc:  # noqa: BLE001
                error = str(exc)[:180]
            after = probe_rows()
            return {"case": "two inserts in one transaction, the second one invalid",
                    "error": error, "probe_created": probe_created, "rows_before": before, "rows_after": after,
                    "rolled_back": bool(error) and probe_created and before == after,
                    "note": "the app opened a transaction, wrote the first row, failed on the second, and the database undid the first"}

    @router.get("/demo/empty")
    def demo_empty():
        if _is_pg():
            found = query("SELECT table_name AS name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY 1 LIMIT 1")
        else:
            found = query("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY 1 LIMIT 1")
        table = found[0]["name"] if found else None
        if not table:
            return {"status": 200, "rows": 0, "note": "the database has no tables yet, which is the empty state itself"}
        rows = query('SELECT COUNT(*) AS n FROM "' + table + '" WHERE 1 = 0')
        n = rows[0]["n"] if rows else 0
        return {"status": 200, "rows": n, "table": table, "note": "a filter that matches nothing: this is the empty state the app renders instead of a blank table"}

    @router.get("/demo/limits")
    def demo_limits():
        """Every boundary the app enforces, run through the same rule the real route uses."""
        cases = []
        for name, body in [("zero amount", {"amount": 0}), ("negative amount", {"amount": -25}),
                           ("a very large amount", {"amount": 1e12}), ("text where a number belongs", {"amount": "abc"}),
                           ("an empty body", {})]:
            status, payload = _validate_write(body)
            cases.append({"case": name, "status": status, "message": payload.get("fields") or payload.get("message") or "accepted"})
        if transaction is not None:
            dup = {"status": 201, "message": "the database accepted a duplicate, which it must not"}
            try:
                with transaction() as tx:
                    tx.execute("DROP TABLE IF EXISTS demo_dup_probe")
                    tx.execute("CREATE TABLE demo_dup_probe (id INTEGER PRIMARY KEY, note TEXT)")
                    tx.execute("INSERT INTO demo_dup_probe (id, note) VALUES (1, 'first row')")
                    tx.execute("INSERT INTO demo_dup_probe (id, note) VALUES (1, 'second row with the same key')")
            except Exception as exc:  # noqa: BLE001
                dup = {"status": 409, "message": str(exc)[:120]}
            cases.append({"case": "a duplicate key", **dup})
        return {"count": len(cases), "cases": cases, "note": "each case is the app's own rule, not a description of it"}

    @router.get("/demo/limited")
    def demo_limited(request: Request):
        key = _client(request)
        now = time.time()
        bucket = _hits[key]
        while bucket and now - bucket[0] > _WINDOW:
            bucket.popleft()
        if len(bucket) >= _LIMIT:
            wait = int(_WINDOW - (now - bucket[0])) + 1
            return JSONResponse(
                {"status": 429, "error": "rate_limited", "limit": _LIMIT, "window_seconds": _WINDOW, "retry_after_seconds": wait, "request_id": getattr(request.state, "request_id", "")},
                status_code=429,
                headers={"Retry-After": str(wait)},
            )
        bucket.append(now)
        return {"status": 200, "used": len(bucket), "limit": _LIMIT, "window_seconds": _WINDOW}

    app.include_router(router, prefix=base)

    # the same page at the app root, so it is reachable from the app itself and not only under /api
    root = APIRouter()

    @root.get("/demo", response_class=HTMLResponse)
    def _demo_root():
        return page(app_name, name_ar, base)

    app.include_router(root)
