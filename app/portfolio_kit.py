"""Production kit for the FastAPI apps in this family.

    from . import portfolio_kit
    portfolio_kit.init(app, query=lambda sql, p=(): db().query(sql, p), app_name="daftar")

What it adds in one place: one JSON log line per request (request id, path, status, ms), a `/status`
page and `/api/status` endpoint fed by status.json (written by CI from the real test, coverage and
load output), an internal error sink backed by a table, and an audit-log helper.

Nothing here invents a number: every figure on the status page is read from status.json or measured
on the request that renders it.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

ROOT = Path(__file__).resolve().parent.parent


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log(level: str, msg: str, **fields) -> None:
    """One JSON object per line on stdout."""
    print(json.dumps({"ts": _now(), "level": level, "msg": msg, **fields}, ensure_ascii=False), flush=True)


def _read_json(name: str, default):
    try:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a missing file is a normal state before the first CI run
        return default


def _commit() -> str:
    return os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("GIT_COMMIT") or os.environ.get("GITHUB_SHA") or "dev"


def status_page(app_name: str, name_ar: str, status_url: str = "/api/status") -> str:
    """The in-app status page: a static shell, every number fetched from the API."""
    return """<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__APP__ · Status</title>
<style>
:root{--ink:#1f2a30;--muted:#52636d;--line:#dbe3e6;--ok:#0f766e;--bad:#b42318;--bg:#f6f9f9}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,'Segoe UI',Arial,sans-serif;line-height:1.5}
main{max-width:860px;margin:0 auto;padding:28px 18px 60px}
a{color:var(--ok)}
h1{font-size:1.5rem;margin:0 0 2px} h1 span{display:block;font-size:1.05rem;color:var(--muted);font-weight:600}
.sub{color:var(--muted);font-size:.9rem;margin:6px 0 22px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 18px;margin:0 0 14px}
.card h2{font-size:1rem;margin:0 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:10px}
.kpi{border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:#f8fbfb}
.kpi b{display:block;font-size:1.5rem;line-height:1.1}
.kpi small{display:block;color:var(--muted);font-size:.8rem;margin-top:4px}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--muted);margin-right:7px;vertical-align:middle}
.dot.ok{background:var(--ok)} .dot.bad{background:var(--bad)}
ul{margin:0;padding-left:18px} li{margin:4px 0;font-size:.92rem}
.muted{color:var(--muted);font-size:.85rem}
code{background:#eef4f4;padding:1px 5px;border-radius:5px;font-size:.85rem}
</style>
</head>
<body>
<main>
  <h1>__APP__ <span dir="rtl" lang="ar">__APP_AR__</span></h1>
  <p class="sub">Every number below comes from the last CI run and from a live check made when this page loaded. <a href="/">Back to the app</a></p>
  <div class="card"><h2>Health</h2>
    <p><span class="dot" id="dot"></span><b id="health">checking…</b></p>
    <div class="grid" id="checks"></div><p class="muted" id="checked"></p></div>
  <div class="card"><h2>Tests and coverage</h2><div class="grid" id="tests"></div><p class="muted" id="ciLine"></p></div>
  <div class="card"><h2>Response time</h2><div class="grid" id="perf"></div>
    <p class="muted">The load figure is measured by <code>scripts/load-test.mjs</code> in CI against the running app; the live figure is the database round trip for this page.</p></div>
  <div class="card"><h2>Errors <span class="muted">(last 24 hours)</span></h2><div class="grid" id="errors"></div></div>
  <div class="card"><h2>What's new <span class="muted" dir="rtl" lang="ar">الجديد</span></h2><ul id="whatsnew" dir="rtl" lang="ar"></ul></div>
</main>
<script>
function el(t,c,x){var n=document.createElement(t); if(c)n.className=c; if(x!=null)n.textContent=x; return n;}
function kpi(l,v,n){var d=el('div','kpi'); d.appendChild(el('b',null,String(v))); d.appendChild(el('small',null,l)); if(n)d.appendChild(el('small',null,n)); return d;}
function put(id,ns){var b=document.getElementById(id); b.innerHTML=''; ns.forEach(function(n){b.appendChild(n);});}
fetch('__STATUS_URL__').then(function(r){return r.json();}).then(function(s){
  var ci=s.ci||{}, live=s.live||{}, t=ci.tests||{}, c=ci.coverage||{}, l=ci.load||{};
  var ok=live.status==='ok';
  document.getElementById('dot').className='dot '+(ok?'ok':'bad');
  document.getElementById('health').textContent=ok?'All checks passed':'Degraded';
  var cs=[]; Object.keys(live.checks||{}).forEach(function(k){var v=live.checks[k]; cs.push(kpi(k, v.ok?'ok':'failed', (v.ms!=null?v.ms+' ms':'')+(v.error?' · '+v.error:'')));});
  put('checks', cs.length?cs:[kpi('dependencies','none','this app has no external dependency to check')]);
  document.getElementById('checked').textContent='Checked '+(live.checkedAt||'')+(live.commit?' · commit '+String(live.commit).slice(0,7):'');
  put('tests',[kpi('automated tests', t.total==null?0:t.total, t.failed?t.failed+' failed':'all passing'), kpi('coverage (lines)', (c.lines==null?0:c.lines)+'%','statements '+(c.statements==null?0:c.statements)+'%')]);
  var line = ci.generated ? 'Last CI run '+(ci.runId||'')+' on '+ci.branch+' at '+String(ci.generatedAt||'').slice(0,19).replace('T',' ')+' UTC, commit '+String(ci.commit||'').slice(0,7) : 'No CI run has written the numbers yet.';
  document.getElementById('ciLine').innerHTML = ci.runUrl ? line+' · <a href="'+ci.runUrl+'">open the run</a>' : line;
  put('perf',[kpi('p95 under load',(l.p95Ms==null?'—':l.p95Ms+' ms'),(l.requests||0)+' requests, '+(l.errors||0)+' errors'), kpi('live database round trip',(live.dbMs==null?'—':live.dbMs+' ms'),'measured for this page')]);
  put('errors',[kpi('reported errors', s.errors24h==null?'—':s.errors24h,'stored in the database, not a third party')]);
  var ul=document.getElementById('whatsnew'); (s.whatsNew||[]).forEach(function(i){ul.appendChild(el('li',null,i));});
  if(!ul.children.length) ul.appendChild(el('li',null,'—'));
}).catch(function(){document.getElementById('health').textContent='Status endpoint did not answer';document.getElementById('dot').className='dot bad';});
</script>
</body>
</html>""".replace("__APP__", app_name).replace("__APP_AR__", name_ar).replace("__STATUS_URL__", status_url)


def init(
    app: FastAPI,
    query=None,
    app_name: str = "app",
    name_ar: str = "حالة النظام",
    db_check=None,
    status_file: str = "status.json",
    whats_new_file: str = "docs/whats-new.json",
    status_path: str = "/api/status",
) -> None:
    """Wire the kit into a FastAPI app."""
    started = time.time()

    @app.middleware("http")
    async def _access_log(request: Request, call_next):
        t = time.perf_counter()
        response = await call_next(request)
        ms = round((time.perf_counter() - t) * 1000, 1)
        rid = getattr(request.state, "request_id", None) or request.headers.get("x-request-id") or uuid.uuid4().hex
        response.headers["X-Response-Time-ms"] = f"{ms}"
        status = response.status_code
        log("error" if status >= 500 else "warn" if status >= 400 else "info", "request",
            app=app_name, requestId=rid, method=request.method, path=request.url.path, status=status, ms=ms)
        return response

    async def health_payload():
        checks = {}
        fn = db_check
        if fn is None and query is not None:
            def fn():
                return query("SELECT 1")
        if fn is not None:
            t = time.perf_counter()
            try:
                fn()
                checks["db"] = {"ok": True, "ms": round((time.perf_counter() - t) * 1000, 1)}
            except Exception as exc:  # noqa: BLE001 - the point is to report any failure
                checks["db"] = {"ok": False, "error": str(exc)[:200], "ms": round((time.perf_counter() - t) * 1000, 1)}
        ok = all(c["ok"] for c in checks.values())
        return {
            "ok": ok,
            "status": "ok" if ok else "degraded",
            "app": app_name,
            "version": os.environ.get("APP_VERSION", "1.1.0"),
            "commit": _commit(),
            "uptimeSeconds": round(time.time() - started),
            "checks": checks,
        }

    router = APIRouter()

    @router.get("/status", response_class=HTMLResponse)
    def status_page_route():
        return status_page(app_name, name_ar, status_path)

    @router.get(status_path)
    async def status_json():
        health = await health_payload()
        live = {"checkedAt": _now(), "uptimeSeconds": round(time.time() - started), "status": health["status"],
                "checks": health["checks"], "commit": health["commit"]}
        errors = None
        if query is not None:
            t = time.perf_counter()
            try:
                query("SELECT 1")
                live["dbMs"] = round((time.perf_counter() - t) * 1000, 1)
                errors = error_count(query)
            except Exception:  # noqa: BLE001
                live["dbMs"] = None
        ci = _read_json(status_file, {"generated": False})
        return {"app": app_name, "ci": ci, "live": live, "errors24h": errors,
                "whatsNew": _read_json(whats_new_file, {}).get("items", [])[:12]}

    @router.post("/api/errors")
    async def report_error(request: Request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        message = str(body.get("message") or "")[:4000]
        if not message:
            return JSONResponse({"stored": False}, status_code=400)
        rid = getattr(request.state, "request_id", "") or ""
        if query is not None:
            try:
                record_error(query, message, str(body.get("stack") or ""), str(body.get("url") or ""),
                             request.headers.get("user-agent", ""), rid)
            except Exception as exc:  # noqa: BLE001
                log("error", "error_sink_failed", error=str(exc)[:200])
        log("warn", "client_error", message=message, url=str(body.get("url") or "")[:200], requestId=rid)
        return JSONResponse({"stored": True}, status_code=202)

    @router.get("/api/errors/summary")
    def errors_summary():
        if query is None:
            return {"count": None}
        try:
            return {"count": error_count(query)}
        except Exception:  # noqa: BLE001
            return {"count": None}

    app.include_router(router)
    app.state.portfolio_health = health_payload


def ensure_error_table(query) -> None:
    query("""CREATE TABLE IF NOT EXISTS error_events (
        id BIGSERIAL PRIMARY KEY, ts TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        message TEXT NOT NULL, stack TEXT, url TEXT, user_agent TEXT, request_id TEXT)""")


def record_error(query, message: str, stack: str = "", url: str = "", user_agent: str = "", request_id: str = "") -> None:
    ensure_error_table(query)
    query(
        "INSERT INTO error_events (message, stack, url, user_agent, request_id) VALUES (?, ?, ?, ?, ?)",
        (message[:4000], stack[:4000], url[:500], user_agent[:500], request_id[:128]),
    )


def error_count(query) -> int:
    rows = query("SELECT COUNT(*) AS n FROM error_events WHERE ts > now() - interval '24 hours'")
    return int(rows[0]["n"]) if rows else 0


def ensure_audit_table(query) -> None:
    query("""CREATE TABLE IF NOT EXISTS audit_log (
        id BIGSERIAL PRIMARY KEY, ts TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
        actor TEXT, entity TEXT NOT NULL, action TEXT NOT NULL, entity_id TEXT, request_id TEXT, detail TEXT)""")


def audit(query, actor: str, entity: str, action: str, entity_id=None, request_id: str = "", detail=None) -> None:
    """Every create, update and delete writes a row: who, what, which record, which request."""
    try:
        ensure_audit_table(query)
        query(
            "INSERT INTO audit_log (actor, entity, action, entity_id, request_id, detail) VALUES (?, ?, ?, ?, ?, ?)",
            (str(actor or "visitor")[:120], entity[:60], action[:60],
             None if entity_id is None else str(entity_id)[:120], str(request_id or "")[:128],
             json.dumps(detail, ensure_ascii=False)[:4000] if detail else None),
        )
    except Exception as exc:  # noqa: BLE001
        log("error", "audit_write_failed", error=str(exc)[:200])
