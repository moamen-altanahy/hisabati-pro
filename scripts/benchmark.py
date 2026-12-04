"""Measures real request latency against a running server over HTTP.
Usage: python scripts/benchmark.py [N_INVOICES]
Seeds a throwaway database (not the live one) with N invoices (each ~half paid), then times the endpoints."""
import json, os, statistics, subprocess, sys, tempfile, time, random
import httpx

N = int(sys.argv[1]) if len(sys.argv) > 1 else 2000
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp()
env = dict(os.environ, DB_PATH=os.path.join(tmp, "bench.db"), WRITE_LIMIT_PER_MIN="1000000", AUTH_LIMIT_PER_MIN="1000")
srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8791", "--log-level", "info"], cwd=root, env=env)
try:
    c = httpx.Client(base_url="http://127.0.0.1:8791", timeout=30)
    for _ in range(50):
        try:
            c.get("/openapi.json"); break
        except Exception:
            time.sleep(0.2)
    c.post("/api/register", json={"email": "bench@example.com", "name": "bench", "password": "benchmark123"})
    cu = c.post("/api/parties", json={"name": "Bench customer", "kind": "customer"}).json()["id"]
    random.seed(1)
    t0 = time.perf_counter()
    for i in range(N):
        inv = c.post("/api/invoices", json={"type": "sale", "party_id": cu, "date": "2026-%02d-%02d" % (random.randint(1, 11), random.randint(1, 28)),
                                            "net_amount": random.randint(100, 50000), "paid_amount": 0}).json()
        if i % 2 == 0:
            c.post("/api/invoices/%d/payments" % inv["id"], json={"date": "2026-11-28", "amount": round(inv["due_cents"] / 200, 2)})
    seed_s = time.perf_counter() - t0
    def timeit(method, url, body=None, n=60):
        ts = []
        for _ in range(n):
            s = time.perf_counter()
            r = c.request(method, url, json=body)
            assert r.status_code < 300, r.text
            ts.append((time.perf_counter() - s) * 1000)
        ts.sort()
        return {"endpoint": method + " " + url, "n": n, "p50_ms": round(statistics.median(ts), 1), "p95_ms": round(ts[int(n * 0.95) - 1], 1)}
    out = {"invoices": N, "seed_seconds": round(seed_s, 1),
           "results": [timeit("GET", "/api/invoices"), timeit("GET", "/api/summary"), timeit("GET", "/api/trial-balance"),
                       timeit("GET", "/api/journal", n=20),
                       timeit("POST", "/api/invoices", {"type": "sale", "party_id": cu, "date": "2026-11-30", "net_amount": 1000, "paid_amount": 0}, n=40)]}
    tb = c.get("/api/trial-balance").json()
    out["trial_balance_balanced"] = tb["balanced"]
    out["journal_lines_total_debit_pounds"] = tb["total_debit_cents"] / 100
    print(json.dumps(out, ensure_ascii=False, indent=1))
finally:
    srv.terminate()
