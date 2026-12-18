"""Every business write in this app leaves an audit row naming the user, the record and the request."""
import os

os.environ.setdefault("SQLITE_PATH", "/tmp/hisabati-audit.db")

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.main import app, _kit_query  # noqa: E402

client = TestClient(app)


def _user(email):
    db.init()
    client.post("/api/register", json={"email": email, "password": "Str0ng-pass-1", "name": email})
    r = client.post("/api/login", json={"email": email, "password": "Str0ng-pass-1"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + (r.json().get("token") or r.json().get("access") or "")}


def _rows():
    return _kit_query("SELECT actor, entity, action, entity_id, request_id FROM audit_log ORDER BY id DESC LIMIT 20")


def test_creating_an_invoice_leaves_an_audit_row():
    auth = _user("audit.one@example.com")
    party = client.post("/api/parties", json={"name": "Audit Customer", "kind": "customer"}, headers=auth)
    assert party.status_code == 201, party.text
    before = len(_rows())
    inv = client.post("/api/invoices", headers=auth, json={
        "type": "sale", "party_id": party.json()["id"], "date": "2026-01-05",
        "description": "audit test", "net_amount": 100, "paid_amount": 0,
    })
    assert inv.status_code == 201, inv.text
    rows = _rows()
    assert len(rows) == before + 1
    assert rows[0]["entity"] == "invoice"
    assert rows[0]["action"] == "create"
    assert rows[0]["actor"] == "audit.one@example.com"
    assert rows[0]["entity_id"] == str(inv.json()["id"])


def test_an_expense_leaves_an_audit_row():
    auth = _user("audit.two@example.com")
    before = len(_rows())
    r = client.post("/api/expenses", headers=auth, json={
        "date": "2026-01-06", "category": "rent", "description": "audit expense", "amount": 50,
    })
    assert r.status_code == 201, r.text
    rows = _rows()
    assert len(rows) == before + 1
    assert rows[0]["entity"] == "expense"
