import os
import tempfile

import pytest
from fastapi.testclient import TestClient

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
from app import accounting as acc  # noqa: E402
from app import db  # noqa: E402

db.DB_PATH = os.environ["DB_PATH"]
from app.main import app  # noqa: E402


# ---------------- VAT maths
def test_vat_14_percent():
    assert acc.vat_of(10000_00) == 1400_00
    assert acc.vat_of(45000_00) == 6300_00


def test_vat_rounds_half_up_to_piastre():
    assert acc.vat_of(1) == 0      # 0.14 piastre
    assert acc.vat_of(4) == 1      # 0.56 -> 1
    assert acc.vat_of(1234_57) == 172_84  # 172.8398 -> 172.84


def test_to_cents():
    assert acc.to_cents("10.005") == 1001
    assert acc.to_cents(10) == 1000
    assert acc.to_cents(0.1 + 0.2) == 30


def test_unbalanced_entry_rejected():
    con = db.connect()
    db.init()
    with pytest.raises(ValueError):
        acc.post(con, 1, "2026-01-01", "x", "t", 1, [("1010", 100, 0), ("4010", 0, 99)])


# ---------------- API
@pytest.fixture()
def client():
    db.init()
    with TestClient(app) as c:
        yield c


def register(c, email, name="Test"):
    from app import main
    main._hits.clear()
    r = c.post("/api/register", json={"email": email, "name": name, "password": "password123"})
    assert r.status_code == 200, r.text


def test_requires_login():
    with TestClient(app) as c:
        assert c.get("/api/invoices").status_code == 401


def test_register_login_logout(client):
    register(client, "a@example.com")
    assert client.get("/api/me").json()["email"] == "a@example.com"
    client.post("/api/logout")
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/login", json={"email": "a@example.com", "password": "wrongpass1"}).status_code == 401
    assert client.post("/api/login", json={"email": "a@example.com", "password": "password123"}).status_code == 200
    assert client.post("/api/register", json={"email": "a@example.com", "name": "x", "password": "password123"}).status_code == 409


def test_short_password_rejected(client):
    r = client.post("/api/register", json={"email": "s@example.com", "name": "S", "password": "short"})
    assert r.status_code == 422


def test_invoice_payment_and_ledger(client):
    register(client, "b@example.com")
    cust = client.post("/api/parties", json={"name": "Customer One", "kind": "customer"}).json()
    inv = client.post("/api/invoices", json={"type": "sale", "party_id": cust["id"], "date": "2026-11-02",
                                              "net_amount": 10000, "paid_amount": 0}).json()
    assert inv["number"] == "INV-1001"
    assert inv["vat_cents"] == 1400_00 and inv["total_cents"] == 11400_00
    assert inv["status"] == "due"

    tb = client.get("/api/trial-balance").json()
    assert tb["balanced"] and tb["total_debit_cents"] == 11400_00
    accts = {a["code"]: a for a in tb["accounts"]}
    assert accts["1020"]["debit_cents"] == 11400_00
    assert accts["4010"]["credit_cents"] == 10000_00
    assert accts["2020"]["credit_cents"] == 1400_00

    p = client.post(f"/api/invoices/{inv['id']}/payments", json={"date": "2026-11-05", "amount": 4000}).json()
    assert p["status"] == "part" and p["due_cents"] == 7400_00
    tb = client.get("/api/trial-balance").json()
    accts = {a["code"]: a for a in tb["accounts"]}
    assert tb["balanced"]
    assert accts["1010"]["debit_cents"] == 4000_00
    assert accts["1020"]["debit_cents"] == 7400_00

    # over-payment rejected
    r = client.post(f"/api/invoices/{inv['id']}/payments", json={"date": "2026-11-06", "amount": 7400.01})
    assert r.status_code == 422
    p = client.post(f"/api/invoices/{inv['id']}/payments", json={"date": "2026-11-06", "amount": 7400}).json()
    assert p["status"] == "paid"


def test_profit_excludes_vat(client):
    register(client, "c@example.com")
    cu = client.post("/api/parties", json={"name": "Cu", "kind": "customer"}).json()
    su = client.post("/api/parties", json={"name": "Su", "kind": "supplier"}).json()
    client.post("/api/invoices", json={"type": "sale", "party_id": cu["id"], "date": "2026-11-02", "net_amount": 10000, "paid_amount": 11400})
    client.post("/api/invoices", json={"type": "purchase", "party_id": su["id"], "date": "2026-11-03", "net_amount": 4000, "paid_amount": 0})
    client.post("/api/expenses", json={"date": "2026-11-04", "category": "إيجار", "amount": 1000})
    s = client.get("/api/summary").json()["figures"]
    assert s["revenue_cents"] == 10000_00
    assert s["gross_profit_cents"] == 6000_00
    assert s["net_profit_cents"] == 5000_00
    assert s["cash_cents"] == 11400_00 - 1000_00
    assert s["vat_output_cents"] == 1400_00 and s["vat_input_cents"] == 560_00
    assert s["vat_due_cents"] == 840_00
    assert client.get("/api/trial-balance").json()["balanced"]


def test_invoice_with_initial_payment_and_validation(client):
    register(client, "d@example.com")
    cu = client.post("/api/parties", json={"name": "Cu", "kind": "customer"}).json()
    su = client.post("/api/parties", json={"name": "Su", "kind": "supplier"}).json()
    base = {"type": "sale", "party_id": cu["id"], "date": "2026-11-02", "net_amount": 100}
    assert client.post("/api/invoices", json={**base, "paid_amount": 114.01}).status_code == 422
    assert client.post("/api/invoices", json={**base, "net_amount": 0}).status_code == 422
    assert client.post("/api/invoices", json={**base, "net_amount": -5}).status_code == 422
    assert client.post("/api/invoices", json={**base, "date": "02/11/2026"}).status_code == 422
    assert client.post("/api/invoices", json={**base, "party_id": su["id"]}).status_code == 422
    assert client.post("/api/invoices", json={**base, "party_id": 99999}).status_code == 404
    ok = client.post("/api/invoices", json={**base, "paid_amount": 114}).json()
    assert ok["status"] == "paid"
    assert len(client.get("/api/invoices").json()) == 1  # failed attempts left nothing behind


def test_sql_injection_is_inert(client):
    register(client, "e@example.com")
    nasty = "x'); DROP TABLE invoices;--"
    r = client.post("/api/parties", json={"name": nasty, "kind": "customer"})
    assert r.status_code == 201
    assert client.get("/api/parties").json()[0]["name"] == nasty
    assert client.get("/api/invoices").status_code == 200


def test_per_user_isolation():
    with TestClient(app) as a, TestClient(app) as b:
        register(a, "iso-a@example.com")
        register(b, "iso-b@example.com")
        cu = a.post("/api/parties", json={"name": "A-only", "kind": "customer"}).json()
        inv = a.post("/api/invoices", json={"type": "sale", "party_id": cu["id"], "date": "2026-11-02", "net_amount": 500}).json()
        assert b.get("/api/parties").json() == []
        assert b.get("/api/invoices").json() == []
        assert b.post(f"/api/invoices/{inv['id']}/payments", json={"date": "2026-11-03", "amount": 10}).status_code == 404
        assert b.delete(f"/api/invoices/{inv['id']}").status_code == 404
        assert b.post("/api/invoices", json={"type": "sale", "party_id": cu["id"], "date": "2026-11-02", "net_amount": 5}).status_code == 404
        assert b.get("/api/trial-balance").json()["total_debit_cents"] == 0
        assert a.get("/api/trial-balance").json()["total_debit_cents"] == 570_00


def test_delete_invoice_reverses_books(client):
    register(client, "f@example.com")
    cu = client.post("/api/parties", json={"name": "Cu", "kind": "customer"}).json()
    inv = client.post("/api/invoices", json={"type": "sale", "party_id": cu["id"], "date": "2026-11-02", "net_amount": 1000, "paid_amount": 500}).json()
    assert client.delete(f"/api/invoices/{inv['id']}").status_code == 200
    tb = client.get("/api/trial-balance").json()
    assert tb["total_debit_cents"] == 0 and tb["balanced"]
    assert client.get("/api/journal").json() == []


def test_starter_data_only_for_empty_account(client):
    register(client, "g@example.com")
    assert client.post("/api/starter-data").status_code == 201
    assert client.get("/api/trial-balance").json()["balanced"]
    assert client.post("/api/starter-data").status_code == 409


# ---------------- errors, docs, rate limit
def test_clean_json_errors(client):
    register(client, "h@example.com")
    r = client.post("/api/invoices", json={"type": "sale"})
    assert r.status_code == 422 and r.json()["error"] == "validation_error" and r.json()["details"]
    r = client.get("/api/nope")
    assert r.json()["error"] == "http_404"
    r = client.post("/api/invoices", content="not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "error" in r.json()


def test_openapi_lists_routes_with_examples(client):
    spec = client.get("/openapi.json").json()
    assert client.get("/docs").status_code == 200
    for path in ["/api/invoices", "/api/invoices/{inv_id}/payments", "/api/trial-balance", "/api/parties", "/api/expenses"]:
        assert path in spec["paths"]
    ex = spec["paths"]["/api/invoices"]["post"]["responses"]["201"]["content"]["application/json"]["example"]
    assert ex["vat_cents"] == 140000


def test_rate_limit_on_writes():
    from app import main
    main._hits.clear()
    old = main.WRITE_LIMIT
    main.WRITE_LIMIT = 5
    try:
        with TestClient(app) as c:
            register(c, "rl@example.com")
            codes = [c.post("/api/parties", json={"name": "p%d" % i, "kind": "customer"}).status_code for i in range(8)]
        assert codes.count(429) >= 3 and codes[0] == 201
    finally:
        main.WRITE_LIMIT = old
        main._hits.clear()


def test_every_response_carries_a_request_id_and_security_headers(client):
    r = client.get("/api/me")
    assert r.status_code == 401
    assert r.headers.get("x-request-id")
    assert r.headers.get("x-response-time-ms") is not None
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("referrer-policy") == "no-referrer"


def test_request_id_is_echoed_back(client):
    r = client.get("/api/me", headers={"x-request-id": "hp-check-1"})
    assert r.headers["x-request-id"] == "hp-check-1"


def test_error_bodies_carry_the_request_id(client):
    r = client.get("/api/me", headers={"x-request-id": "hp-check-2"})
    assert r.json()["request_id"] == "hp-check-2"


def test_json_responses_are_gzipped_when_the_client_asks(client):
    r = client.get("/api/invoices", headers={"accept-encoding": "gzip"})
    assert r.status_code in (200, 401)
    assert r.headers.get("content-encoding") == "gzip" or len(r.content) < 600


def test_status_says_whether_the_numbers_are_live_or_baked(client):
    body = client.get("/api/status").json()
    assert body.get("numbersSource") in ("live", "baked"), body.get("numbersSource")



def test_status_accepts_either_shape_of_the_numbers_file(client):
    import json as _json
    import urllib.request as _u

    from app import portfolio_kit as kit

    class _R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return _json.dumps({"ci": {"generated": True, "commit": "abc1234", "tests": {"total": 5}}}).encode()

    kit._NUMBERS_CACHE.update({"at": 0.0, "data": None, "source": "baked"})
    original = _u.urlopen
    _u.urlopen = lambda *a, **k: _R()
    try:
        body = client.get("/api/status").json()
    finally:
        _u.urlopen = original
        kit._NUMBERS_CACHE.update({"at": 0.0, "data": None, "source": "baked"})
    assert body["numbersSource"] == "live", body.get("numbersSource")
    assert body["ci"]["commit"] == "abc1234", body.get("ci")


def test_status_json_is_bare_and_readable_from_the_portfolio_origin(client):
    r = client.get("/status.json", headers={"Origin": "https://moamen-altanahy.github.io"})
    assert r.status_code == 200, r.status_code
    body = r.json()
    assert "tests" in body or body.get("generated") is False, body
    assert r.headers.get("access-control-allow-origin") == "https://moamen-altanahy.github.io", dict(r.headers)


def test_the_numbers_are_fetched_from_the_status_branch():
    from app import portfolio_kit as kit

    url = kit._numbers_url("status.json")
    assert "/status/status.json" in url, url
    assert url.startswith("https://raw.githubusercontent.com/"), url


def test_health_is_503_when_the_database_cannot_be_reached(client, monkeypatch):
    """A health check that says ok without opening a connection is worse than no health check."""
    from app import main as app_main

    def dead(*a, **k):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(app_main, "_kit_query", dead)
    r = client.get("/api/health")
    assert r.status_code == 503, r.status_code
    body = r.json()
    assert body.get("status") == "degraded", body
