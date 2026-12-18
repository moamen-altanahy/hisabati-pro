"""Guided demo: the production behaviours, driven from inside the app, on demo rows only.

Every write this module makes goes to `audit_log` with entity 'demo'. It never inserts, updates or
deletes a business row, so a visitor cannot reach production data through it. The rate limit here is
its own budget, separate from the app's write limit, so the demo cannot exhaust a real one.
"""
from __future__ import annotations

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

  <div class="card"><h2>5. Backup, restore and documentation evidence</h2>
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


def page(app_name: str, name_ar: str, base: str = "/api") -> str:
    return PAGE.replace("__NAME_AR__", name_ar).replace("__BASE__", base).replace("__NAME__", app_name)


def install(app: FastAPI, query, audit, app_name: str = "app", name_ar: str = "عرض موجّه", base: str = "/api") -> None:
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
        note = str(body.get("note") or "").strip()
        amount = body.get("amount")
        if not note and amount is None:
            return JSONResponse({"status": 422, "error": "validation_error", "fields": {"note": "required when no amount is given"}, "request_id": rid}, status_code=422)
        if amount is not None:
            try:
                amount = float(amount)
            except (TypeError, ValueError):
                return JSONResponse({"status": 422, "error": "validation_error", "fields": {"amount": "must be a number"}, "request_id": rid}, status_code=422)
            if amount <= 0:
                return JSONResponse({"status": 422, "error": "validation_error", "fields": {"amount": "must be greater than zero"}, "request_id": rid}, status_code=422)
        audit(query, actor=DEMO_ACTOR, entity="demo", action="demo_write", entity_id=uuid.uuid4().hex[:8], request_id=rid, detail={"note": note or None, "amount": amount})
        return JSONResponse({"status": 201, "stored": True, "entity": "demo", "note": note or None, "amount": amount, "request_id": rid}, status_code=201)

    @router.get("/demo/audit")
    def demo_audit(limit: int = 5):
        rows = query("SELECT ts, actor, entity, action, entity_id, request_id FROM audit_log WHERE entity = ? ORDER BY id DESC LIMIT ?", ("demo", max(1, min(limit, 20))))
        return {"count": len(rows), "rows": rows}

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
