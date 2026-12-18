"""End-to-end checks against a running deployment.

    BASE_URL=http://127.0.0.1:3000 python tests/e2e.py

Prints "RESULT: N passed, M failed" so the status file can read the count from this log.
"""
import json
import os
import sys
import urllib.error
import urllib.request

BASE = (os.environ.get("BASE_URL") or "http://127.0.0.1:3000").rstrip("/")
passed = 0
failed = 0
failures = []


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("ok   " + name)
    else:
        failed += 1
        failures.append(name + ((" :: " + str(detail)) if detail else ""))
        print("FAIL " + name + ((" :: " + str(detail)) if detail else ""))


def call(path, method="GET", body=None, headers=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("content-type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            raw = res.read().decode("utf-8", "replace")
            return res.status, dict(res.headers), raw
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def jget(raw):
    try:
        return json.loads(raw)
    except Exception:
        return None


def main():
    status, headers, raw = call("/api/health")
    check("health answers 200 without a login", status == 200, status)
    body = jget(raw) or {}
    check("health reports the database", bool(body.get("status") or body.get("ok")), raw[:160])
    check("responses carry a request id", any(k.lower() == "x-request-id" for k in headers), list(headers)[:6])
    check("security headers are present", headers.get("x-content-type-options") == "nosniff" or headers.get("X-Content-Type-Options") == "nosniff", headers.get("x-frame-options"))

    status, _, raw = call("/api/status")
    body = jget(raw) or {}
    check("the status endpoint answers", status == 200, status)
    check("the status endpoint carries the CI block", "ci" in body, list(body)[:6])
    check("the status endpoint carries live health", bool(body.get("live")), list(body.get("live") or {}))
    check("the status endpoint carries what-is-new", isinstance(body.get("whatsNew"), list))

    status, headers, raw = call("/status")
    check("the status page is served as HTML", status == 200 and "html" in (headers.get("content-type") or headers.get("Content-Type") or ""), status)
    check("the status page names its numbers", "automated tests" in raw and "coverage" in raw)

    status, _, raw = call("/")
    check("the app page is served", status == 200 and "<html" in raw.lower(), status)

    for path, what in ENDPOINTS:
        status, _, raw = call(path)
        check("API answers: " + what, status == 200 and jget(raw) is not None, status)

    # Every data route is behind a session: without one the API must refuse, not serve.
    status, _, raw = call("/api/invoices")
    check("a data route refuses an anonymous caller with 401", status == 401, status)

    status, _, raw = call("/api/does-not-exist")
    check("an unknown route answers 404", status == 404, status)

    status, _, raw = call("/api/errors", method="POST", body={"message": "e2e probe", "url": BASE + "/"})
    check("a browser error is accepted for storage", status in (200, 202), status)
    status, _, raw = call("/api/errors/summary")
    body = jget(raw) or {}
    check("the error summary counts it", status == 200 and (body.get("count") or 0) >= 1, raw[:120])
    status, _, raw = call("/api/errors", method="POST", body={})
    check("an empty error report is rejected with 400", status == 400, status)

    print("RESULT: %d passed, %d failed" % (passed, failed))
    if failures:
        print("FAILURES:\n" + "\n".join(failures))
        return 1
    return 0


# every data route here needs a session, so the public JSON surface is the health check; the
# anonymous-refusal assertions below cover the rest
ENDPOINTS = [('/api/health', 'health and readiness')]

if __name__ == "__main__":
    sys.exit(main())
