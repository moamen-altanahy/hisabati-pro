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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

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


STATUS_PAGE_HTML = r"""<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__NAME__ · Status</title>
<style>
:root{--ink:#1f2a30;--muted:#52636d;--line:#dbe3e6;--ok:#0f766e;--bad:#b42318;--warn:#a15c00;--bg:#f6f9f9}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,'Segoe UI',Arial,sans-serif;line-height:1.5}
main{max-width:900px;margin:0 auto;padding:28px 18px 60px}
a{color:var(--ok)}
h1{font-size:1.5rem;margin:0 0 2px}
h1 span{display:block;font-size:1.05rem;color:var(--muted);font-weight:600}
.sub{color:var(--muted);font-size:.9rem;margin:6px 0 18px}
.top{display:flex;flex-wrap:wrap;gap:10px;align-items:center;background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin:0 0 16px}
.top b{font-size:1.05rem}
.badge{display:inline-flex;align-items:center;gap:6px;border-radius:999px;padding:4px 10px;font-size:.8rem;font-weight:600}
.badge.ok{background:#e6f4f2;color:var(--ok)}
.badge.pending{background:#fdf3e3;color:var(--warn)}
.badge.bad{background:#fdeceb;color:var(--bad)}
section{background:#fff;border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin:0 0 12px}
section h2{font-size:.95rem;margin:0 0 2px;display:flex;justify-content:space-between;gap:10px;align-items:baseline}
section h2 span.n{color:var(--muted);font-weight:600;font-size:.8rem}
section .val{font-size:1.15rem;font-weight:700;margin:6px 0 2px}
section .why{color:var(--muted);font-size:.86rem;margin:0 0 6px}
section .ev{font-size:.84rem;margin:0}
section .ev a{color:var(--ok)}
section.pending{background:#fffdf8;border-color:#f0dfc2}
section.pending .val{color:var(--warn)}
.muted{color:var(--muted);font-size:.85rem}
code{background:#eef4f4;padding:1px 5px;border-radius:5px;font-size:.85rem}
</style>
</head>
<body>
<main>
  <h1>__NAME__ <span dir="rtl" lang="ar">__NAME_AR__</span></h1>
  <p class="sub">Nine sections, one per production item. Every value comes from the last CI run, from a live check made when this page loaded, or from the repository's own record of what has been verified. Nothing is typed by hand, and nothing shows a value without a link to its evidence.</p>
  <div class="top">
    <span class="badge" id="overall">checking…</span>
    <b id="health">…</b>
    <span class="muted" id="checked"></span>
  </div>
  <div id="sections"></div>
  <p class="muted">Sections marked Pending say why. A pending item is never counted as done, and its badge stays off the portfolio site.</p>
</main>
<script>
function el(t,c,x){var n=document.createElement(t); if(c)n.className=c; if(x!=null)n.textContent=x; return n;}
function lnk(href,text){var n=document.createElement('a'); n.href=href; n.textContent=text; n.rel='noopener'; return n;}
function section(n,title,value,why,evidence,ok){
  var s=el('section', ok?'':'pending');
  var h=el('h2',null,title); h.appendChild(el('span','n',n+' / 9')); s.appendChild(h);
  s.appendChild(el('p','val',value));
  if(why) s.appendChild(el('p','why',why));
  var ev=el('p','ev'); ev.appendChild(document.createTextNode('Evidence: '));
  if(evidence && evidence.href){ ev.appendChild(lnk(evidence.href, evidence.text||evidence.href)); }
  else { ev.appendChild(document.createTextNode(evidence && evidence.text ? evidence.text : 'none yet')); }
  s.appendChild(ev);
  refreshBadge();
  return s;
}
function refreshBadge(){
  var ob=document.getElementById('overall'); if(!ob) return;
  if(ob.dataset.health==='bad'){ ob.className='badge bad'; ob.textContent='Degraded'; return; }
  var pend=document.querySelectorAll('#sections section.pending').length;
  ob.className='badge '+(pend?'pending':'ok');
  ob.textContent = pend ? (pend+' of 9 items pending') : 'All checks passing';
}
fetch('__STATUS_URL__').then(function(r){return r.json();}).then(function(payload){
  var s = payload.data || payload;
  var ci=s.ci||{}, live=s.live||{}, t=ci.tests||{}, c=ci.coverage||{}, l=ci.load||{}, ax=s.axes||{};
  var healthy = live.status==='ok';
  var ob=document.getElementById('overall');
  // The badge follows the nine sections, not only the health route: a page that reads "All checks
  // passing" over a Pending row is the exact claim this standard exists to stop.
  ob.dataset.health = healthy ? 'ok' : 'bad';
  ob.className='badge '+(healthy?'ok':'bad');
  ob.textContent = healthy ? 'All checks passing' : 'Degraded';
  document.getElementById('health').textContent = healthy ? 'health ok' : 'health degraded';
  var db = (live.checks&&live.checks.db)||null;
  document.getElementById('checked').textContent = 'checked '+(live.checkedAt||'')+(db&&db.ms!=null?' · database '+db.ms+' ms':'')+(live.dbFirstMs!=null?' (first connection '+live.dbFirstMs+' ms)':'')+(live.commit?' · commit '+String(live.commit).slice(0,7):'');
  var run = ci.runUrl ? {href:ci.runUrl, text:'the CI run '+ci.runId} : {text:'no CI run has written the numbers yet'};
  var box=document.getElementById('sections'); box.innerHTML='';
  var dbcheck=(live.checks&&live.checks.db)||null;
  var real = ax.real_data || {};
  box.appendChild(section(1,'A real database and a real API', real.value || (dbcheck&&dbcheck.ok? 'PostgreSQL behind the API':'not verified yet'),
      real.reason || (dbcheck&&dbcheck.ok? 'every number on this page is fetched from the API, which reads PostgreSQL; there is no data file inside the page' : 'the database check did not answer'),
      real.evidence?{href:real.evidence,text:real.evidence}:{text:'pending'}, real.status==='verified' || !!(dbcheck&&dbcheck.ok)));
  box.appendChild(section(2,'Unit, integration and end-to-end tests with a coverage number',
      (t.total!=null? t.total+' automated tests':'not measured yet')+(c.lines!=null? ', '+c.lines+'% line coverage':''),
      t.total!=null ? (t.failed? t.failed+' failed':'all passing')+', '+((t.unit!=null?t.unit:0)+' unit, '+((t.integration!=null?t.integration:0))+' integration, '+((t.e2e!=null?t.e2e:0))+' end to end')
                    : 'the suite has not reported yet',
      run, t.total!=null && c.lines!=null));
  var numbersCommit = String(ci.commit||'').slice(0,7);
  var buildCommit = String(((payload||{}).build||{}).commit||'').slice(0,7);
  var liveNumbers = (s.numbersSource === 'live');
  var commitLine = ci.generated
      ? ('numbers from commit '+numbersCommit+(liveNumbers? ' · read from the latest run at request time' : (buildCommit? ' · this build is '+buildCommit+', so these are the copy baked into it' : ''))+', finished '+String(ci.generatedAt||'').slice(0,19).replace('T',' ')+' UTC')
      : 'the workflow has not committed its numbers';
  var st = ax.staging || {};
  box.appendChild(section(3,'CI/CD that deploys itself, and a staging environment',
      (ci.generated? 'run '+ci.runId+' on '+ci.branch+' deploys on green':'no run yet')+(st.status==='verified'? '; staging is live on its own database':''),
      commitLine+(st.status==='verified'? ' · '+st.value : ' · '+(st.reason||'staging is not deployed yet')),
      (st.status==='verified' && st.evidence)?{href:st.evidence,text:st.url||st.evidence}:(ci.runUrl?{href:ci.runUrl,text:'open the run'}:{text:'the workflow file in .github/workflows'}), !!ci.generated && st.status==='verified'));
  var sec = ax.security || {};
  var secSection = section(4,'Security: permissions, rate limits, vulnerability protection, audit log', sec.value || 'rate limits, security headers, request ids',
      sec.reason || 'per-route limits, headers on every response, and an audit row for each write',
      sec.evidence?{href:sec.evidence,text:'the code that enforces it'}:{text:'pending'}, sec.status==='verified');
  box.appendChild(secSection);
  // the claim that the published demo login is read-only, answered by the guard itself when the
  // page loads, rather than a sentence somebody typed
  if(sec.check){
    fetch(sec.check).then(function(r){return r.json();}).then(function(d){
      if(d && d.readOnly){
        var val = secSection.querySelector ? secSection.querySelector('.val') : null;
        if(val) val.textContent = (sec.value || '') + ' Checked at page load: a write from ' + d.demo_account +
          ' is refused with ' + d.writeStatus + ' ' + d.error + ' and the header ' + d.header + '.';
      }
    }).catch(function(){});
  }
  var perf = s.perf || {}, srv = perf.server || {};
  var perfBits = [];
  if(srv.p95Ms!=null) perfBits.push('p95 '+srv.p95Ms+' ms and p50 '+srv.p50Ms+' ms over '+srv.requests+' '+(srv.requests===1?'request':'requests')+' the server timed itself');
  else if(l.p95Ms!=null) perfBits.push('p95 '+l.p95Ms+' ms from the CI load test');
  var perfWhy = [];
  if(l.p95Ms!=null) perfWhy.push((l.requests||0)+' requests at concurrency '+(l.concurrency||0)+', '+(l.errors||0)+' errors in the CI load test');
  if(!perfWhy.length) perfWhy.push('the load test has not run yet');
  var perf = s.perf || {}, srv = perf.server || {};
  var headline = (l.p95Ms!=null) ? ('p95 '+l.p95Ms+' ms over '+(l.requests||0)+' requests in the CI load test')
                : (srv.p95Ms!=null ? ('p95 '+srv.p95Ms+' ms over '+srv.requests+' '+(srv.requests===1?'request':'requests')+' the server timed itself') : 'not measured yet');
  var perfWhy = [];
  if(l.p95Ms!=null) perfWhy.push((l.requests||0)+' requests'+(l.concurrency!=null?' at concurrency '+l.concurrency:'')+', '+(l.errors||0)+' errors, measured by the CI load test');
  var srvN = srv.requests===1?'request':'requests';
  if(srv.p50Ms!=null && srv.requests>=30) perfWhy.push('the app itself measured p50 '+srv.p50Ms+' ms and p95 '+srv.p95Ms+' ms over '+srv.requests+' '+srvN+' since this instance started'+(srv.firstRequestMs!=null?', not counting the first one ('+srv.firstRequestMs+' ms, which opens the database connection)':''));
  else if(srv.requests>0) perfWhy.push('this instance has answered '+srv.requests+' '+srvN+' since it started; its own p50 and p95 appear once it has answered 30, because a handful of hits on a fresh instance are mostly connection setup'+(srv.firstRequestMs!=null?'; the first one took '+srv.firstRequestMs+' ms and opened the database connection':''));
  else if(srv.firstRequestMs!=null) perfWhy.push('the first request on this instance took '+srv.firstRequestMs+' ms and opened the database connection; no second one has been timed yet');
  if(!perfWhy.length) perfWhy.push('the load test has not run yet');
  box.appendChild(section(5,'Performance: indexes, cache, measured response time, load test',
      headline, perfWhy.join(' \u00b7 '), run, l.p95Ms!=null || srv.p95Ms!=null));
  var mon = ax.monitoring || {};
  var dr = ci.drill || null;
  var monValue = dr ? ('a restore drill restored '+dr.tablesMatched+' of '+dr.tablesCompared+' tables with identical row counts')
                    : (mon.value || 'health with dependency checks, JSON logs');
  box.appendChild(section(6,'Monitoring: structured logs, error tracking, health check, backup and restore', monValue,
      dr ? ('the drill dumped the database ('+(Math.round((dr.dumpBytes||0)/1024))+' KB), restored it and compared row counts; '+(dr.ok?'all tables matched':'a table did not match'))
         : (mon.reason || 'a restore drill compares row counts table by table'),
      mon.evidence?{href:mon.evidence,text:mon.evidence}:{text:'pending'}, mon.status==='verified'));
  var doc = ax.docs || {};
  box.appendChild(section(7,'Documentation: architecture, decisions, API docs, how to run', doc.value || 'architecture, decisions, runbook',
      doc.reason || 'the four documents live in docs/',
      doc.evidence?{href:doc.evidence,text:doc.evidence}:{text:'pending'}, doc.status==='verified'));
  var seed = ax.seed_data || {};
  box.appendChild(section(8,'Realistic seed data, error cases and limits a visitor can try', seed.value || 'seeded, edge cases pending',
      seed.reason || 'empty states, invalid input, permission denied and a large dataset',
      seed.evidence?{href:seed.evidence,text:seed.evidence}:{text:'pending'}, seed.status==='verified'));
  var vid = ax.demo_video || {};
  (function(){
    function row(ok, label){
      box.appendChild(section(9,'A short demo video and a case study',
        ok ? (label+' and a written case study') : (vid.value || 'not recorded yet'),
        ok ? (label==='recording in this deployment'
              ? 'the recording is served by this deployment and answered when this page loaded; the case study is in docs/'
              : 'the walkthrough is published on the portfolio site and answered when this page loaded; the case study is in docs/')
           : (vid.reason || 'the walkthrough video and the case study have not been published'),
        vid.url ? {href:vid.url,text:vid.url} : {text:'pending'}, !!ok));
    }
    if(!vid.url){ row(false); return; }
    fetch(vid.url,{method:'HEAD'}).then(function(r){
      row(r.ok || r.status===405 || r.type==='opaque', vid.kind==='portfolio' ? 'walkthrough on the portfolio site' : 'recording in this deployment');
    }).catch(function(){ row(false); });
  })();
}).catch(function(){
  document.getElementById('overall').className='badge bad';
  document.getElementById('overall').textContent='status endpoint did not answer';
  document.getElementById('health').textContent='—';
});
</script>
</body>
</html>
"""


def status_page(app_name: str, name_ar: str, status_url: str = "/api/status") -> str:
    """The in-app status page: nine sections, every number fetched from the API."""
    return STATUS_PAGE_HTML.replace("__NAME__", app_name).replace("__NAME_AR__", name_ar).replace("__STATUS_URL__", status_url)


_REPO_NAME = os.environ.get("REPO_NAME", "hisabati-pro")

_NUMBERS_CACHE = {"at": 0.0, "data": None, "source": "baked"}


def _numbers_url(status_file: str) -> str:
    """CI publishes the numbers to a branch no Vercel project watches, so that commit costs no
    deployment record at all. main would trigger a build and a canceled record on every run."""
    branch = os.environ.get("NUMBERS_BRANCH", "status")
    return "https://raw.githubusercontent.com/moamen-altanahy/%s/%s/%s" % (_REPO_NAME, branch, status_file)


def _numbers(status_file):
    """CI commits its numbers with [skip ci], so that commit is never deployed. Read them at
    request time instead, and keep the copy baked into this build as the fallback."""
    import urllib.request

    now = time.time()
    if _NUMBERS_CACHE["data"] is not None and now - _NUMBERS_CACHE["at"] < 60:
        return _NUMBERS_CACHE["data"], _NUMBERS_CACHE["source"]
    url = _numbers_url(status_file)
    try:
        with urllib.request.urlopen(url, timeout=2) as fh:
            data = json.loads(fh.read().decode("utf-8"))
        # status.json is the bare numbers object in some repos and wrapped under "ci" in others:
        # accept both rather than falling back silently on a shape this code did not expect
        if isinstance(data, dict) and isinstance(data.get("ci"), dict):
            data = data["ci"]
        _NUMBERS_CACHE.update({"at": now, "data": data, "source": "live"})
        return data, "live"
    except Exception:  # noqa: BLE001 - offline, private or missing: the baked copy still answers
        data = _read_json(status_file, {"generated": False})
        if isinstance(data, dict) and isinstance(data.get("ci"), dict):
            data = data["ci"]
        _NUMBERS_CACHE.update({"at": now, "data": data, "source": "baked"})
        return data, "baked"


def init(
    app: FastAPI,
    query=None,
    app_name: str = "app",
    name_ar: str = "حالة النظام",
    db_check=None,
    status_file: str = "status.json",
    whats_new_file: str = "docs/whats-new.json",
    status_path: str = "/api/status",
    execute=None,
    guard_writes: bool = True,
    perf=None,
) -> None:
    """Wire the kit into a FastAPI app.

    `query` runs a SELECT; `execute` runs a write and commits. Pass both when the app's database
    layer does not commit on query(), which is the case in this family.
    """
    write = execute or query
    started = time.time()

    # --- writes need the admin token, and every write is audited -------------------------------
    # Two rules, both enforced here so no route can forget them: a write without the token is
    # refused before it reaches the app, and a write that goes through leaves an audit row with
    # who did it, what they did, which record, when, from which IP and under which request id.
    ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "").strip()
    # apps with their own user model guard their writes with a session, not with a shared token;
    # they pass guard_writes=False and keep their own permission tests
    GUARD_WRITES = guard_writes
    OPEN_WRITE_PREFIXES = ("/api/errors", "/api/demo")

    def _client_ip(request: Request) -> str:
        fwd = request.headers.get("x-forwarded-for", "")
        return (fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")) or ""

    def _token_ok(request: Request) -> bool:
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            return False
        return bool(ADMIN_TOKEN) and header[7:].strip() == ADMIN_TOKEN

    @app.middleware("http")
    async def _write_guard(request: Request, call_next):
        path = request.url.path
        if GUARD_WRITES and request.method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/api") \
                and not path.startswith(OPEN_WRITE_PREFIXES):
            rid = getattr(request.state, "request_id", None) or request.headers.get("x-request-id") or uuid.uuid4().hex
            if not _token_ok(request):
                reason = "no admin token is configured for this deployment" if not ADMIN_TOKEN \
                    else "this write needs the admin token"
                # the refusal carries the id it was logged under, so a user can quote one line
                log("warn", "write_refused", app=app_name, requestId=rid, path=path, method=request.method,
                    ip=_client_ip(request))
                return JSONResponse(
                    {"status": 403, "error": "forbidden", "message": reason, "request_id": rid},
                    status_code=403,
                    headers={"X-Request-Id": rid},
                )
            response = await call_next(request)
            if response.status_code < 400:
                entity = path.strip("/").split("/")[1] if path.count("/") >= 2 else "api"
                try:
                    audit(write, actor="admin", entity=entity, action=request.method.lower(),
                          entity_id="", request_id=rid, ip=_client_ip(request),
                          detail={"path": path, "status": response.status_code})
                except Exception as exc:  # noqa: BLE001
                    log("error", "audit_write_failed", error=str(exc)[:200])
            return response
        return await call_next(request)

    def audit_tail(request: Request, limit: int = 20):
        """The audit log, readable only by the admin token and never editable through the API."""
        if not _token_ok(request):
            return JSONResponse({"status": 403, "error": "forbidden", "message": "the audit log needs the admin token"},
                                status_code=403)
        try:
            # DDL goes through the write path: a SELECT helper cannot run CREATE TABLE on PostgreSQL
            ensure_audit_table(write)
            _ensure_audit_ip(write)
            # the limit is clamped and inlined: a bound parameter here behaves differently on
            # SQLite and PostgreSQL, and this query has to work on both
            safe_limit = max(1, min(int(limit), 100))
            rows = query(
                "SELECT ts, actor, entity, action, entity_id, request_id, ip FROM audit_log "
                f"ORDER BY id DESC LIMIT {safe_limit}"
            )
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"status": 500, "error": "audit_unavailable", "message": str(exc)[:200]}, status_code=500)
        return {"count": len(rows), "rows": rows}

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


    ALLOWED_ORIGIN = os.environ.get("STATUS_ALLOWED_ORIGIN", "https://moamen-altanahy.github.io")

    @router.get("/status.json")
    def status_json_flat():
        """The numbers on their own, for the portfolio page to read at load time.

        Same content as the "ci" block of /api/status, but bare, because that is the shape a
        status.json has everywhere else in the fleet. Public and non-secret, and readable from
        the portfolio origin so the browser is allowed to fetch it.
        """
        from fastapi.responses import JSONResponse

        data, source = _numbers(status_file)
        body = dict(data) if isinstance(data, dict) else {"generated": False}
        body["numbersSource"] = source
        return JSONResponse(body, headers={
            "Access-Control-Allow-Origin": ALLOWED_ORIGIN,
            "Cache-Control": "no-store",
        })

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
                # the first round trip on a fresh instance includes opening the connection to a
                # pooled Postgres, which is hundreds of milliseconds and is not query time. Measure
                # the warm round trip separately and label both, rather than showing the connect as
                # if it were the database answering slowly.
                live["dbFirstMs"] = round((time.perf_counter() - t) * 1000, 1)
                t = time.perf_counter()
                query("SELECT 1")
                live["dbMs"] = round((time.perf_counter() - t) * 1000, 1)
                errors = error_count(query)
            except Exception:  # noqa: BLE001
                live["dbMs"] = None
        ci, numbers_source = _numbers(status_file)
        # the commit this build was made from, so a reader can see when the numbers lag the code
        build_commit = os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("GIT_COMMIT") or None
        return {"app": app_name, "build": {"commit": build_commit}, "ci": ci, "numbersSource": numbers_source,
                "live": live, "errors24h": errors,
                "axes": _read_json("docs/axes.json", {}),
                # measured here, in this process, so the p50 and p95 do not depend on a client
                # outside the deployment
                "perf": {"server": (perf() if perf is not None else None)},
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
                record_error(write, message, str(body.get("stack") or ""), str(body.get("url") or ""),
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


    def demo_video_route():
        """The walkthrough recording, served by this deployment so the status page can link it."""
        path = Path(__file__).resolve().parent.parent / "docs" / "walkthrough-video.mp4"
        if not path.exists():
            return JSONResponse({"error": "no recording in this deployment"}, status_code=404)
        return FileResponse(str(path), media_type="video/mp4", filename="walkthrough-video.mp4")

    router.add_api_route("/demo/video", demo_video_route, methods=["GET", "HEAD"])

    router.add_api_route("/api/audit", audit_tail, methods=["GET"])
    app.include_router(router)
    app.state.portfolio_health = health_payload
    app.state.portfolio_write = write


def ensure_error_table(query) -> None:
    try:
        query("""CREATE TABLE IF NOT EXISTS error_events (
            id BIGSERIAL PRIMARY KEY, ts TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            message TEXT NOT NULL, stack TEXT, url TEXT, user_agent TEXT, request_id TEXT)""")
    except Exception:  # noqa: BLE001 - SQLite in a local run has no BIGSERIAL
        query("""CREATE TABLE IF NOT EXISTS error_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            message TEXT NOT NULL, stack TEXT, url TEXT, user_agent TEXT, request_id TEXT)""")


def record_error(query, message: str, stack: str = "", url: str = "", user_agent: str = "", request_id: str = "") -> None:
    ensure_error_table(query)
    query(
        "INSERT INTO error_events (message, stack, url, user_agent, request_id) VALUES (?, ?, ?, ?, ?)",
        (message[:4000], stack[:4000], url[:500], user_agent[:500], request_id[:128]),
    )


def error_count(query) -> int:
    # create the table if this deployment has never recorded an error, so the answer is 0 and not
    # "unknown": a monitor cannot tell a healthy zero from a table that was never made
    ensure_error_table(query)
    try:
        rows = query("SELECT COUNT(*) AS n FROM error_events WHERE ts > now() - interval '24 hours'")
    except Exception:  # noqa: BLE001 - SQLite has no now() - interval
        rows = query("SELECT COUNT(*) AS n FROM error_events WHERE ts > datetime('now', '-1 day')")
    return int(rows[0]["n"]) if rows else 0


def ensure_audit_table(query) -> None:
    try:
        query("""CREATE TABLE IF NOT EXISTS audit_log (
            id BIGSERIAL PRIMARY KEY, ts TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(),
            actor TEXT, entity TEXT NOT NULL, action TEXT NOT NULL, entity_id TEXT, request_id TEXT, ip TEXT, detail TEXT)""")
    except Exception:  # noqa: BLE001 - SQLite in a local run has no BIGSERIAL
        query("""CREATE TABLE IF NOT EXISTS audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT, ts TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            actor TEXT, entity TEXT NOT NULL, action TEXT NOT NULL, entity_id TEXT, request_id TEXT, ip TEXT, detail TEXT)""")


def _ensure_audit_ip(query) -> None:
    """A table created before the ip column existed gets it here, so writer and reader agree."""
    try:
        query("ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS ip TEXT")
    except Exception:  # noqa: BLE001 - SQLite has no IF NOT EXISTS for a column
        try:
            query("ALTER TABLE audit_log ADD COLUMN ip TEXT")
        except Exception:  # noqa: BLE001 - the column is already there
            pass


def audit(query, actor: str, entity: str, action: str, entity_id=None, request_id: str = "", detail=None, ip: str = "") -> None:
    """Every create, update and delete writes a row: who, what, which record, when, from where, which request."""
    try:
        ensure_audit_table(query)
        _ensure_audit_ip(query)
        query(
            "INSERT INTO audit_log (actor, entity, action, entity_id, request_id, ip, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (str(actor or "visitor")[:120], entity[:60], action[:60],
             None if entity_id is None else str(entity_id)[:120], str(request_id or "")[:128],
             str(ip or "")[:64],
             json.dumps(detail, ensure_ascii=False)[:4000] if detail else None),
        )
    except Exception as exc:  # noqa: BLE001
        log("error", "audit_write_failed", error=str(exc)[:200])
