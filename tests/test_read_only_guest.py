"""The demo login published on the portfolio homepage must not let one visitor change another's view.

guest@hisabati.app is printed on the portfolio page, so anyone can sign in to it. When it was a
normal account, the first visitor to add or delete an invoice changed what every later visitor saw,
and the numbers in the case study stopped matching the app. It is now read-only: these tests hold
that the guest can read everything, that every write is refused with a message and a request id
rather than a broken page, and that an ordinary account can still write.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

GUEST_EMAIL = "guest@hisabati.app"
GUEST_PASSWORD = "Guest-2026-Hisabati"
OWNER_EMAIL = "someone-with-their-own-books@example.com"
OWNER_PASSWORD = "TheirOwnBooks2026"

INVOICE = {"type": "sale", "party_id": 1, "date": "2026-11-02", "description": "a sale", "net_amount": 100.0}


@pytest.fixture(autouse=True)
def _clear_rate_limits():
    """The suite signs in more often than one IP is allowed to: the limiter is not what is on test."""
    from app import main as app_main

    app_main._hits.clear()
    yield
    app_main._hits.clear()


def _client():
    from app import db

    db.init()
    from app.main import app

    return TestClient(app)


def _account(client, email, password):
    """Register the account if it is not there yet, then sign in."""
    client.post("/api/register", json={"email": email, "name": "Someone", "password": password})
    r = client.post("/api/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return client


def _guest():
    return _account(_client(), GUEST_EMAIL, GUEST_PASSWORD)


def _party_id(client) -> int:
    r = client.post("/api/parties", json={"name": "A customer", "kind": "customer", "phone": ""})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_the_guest_can_still_read_everything():
    guest = _guest()
    for path in ("/api/me", "/api/invoices", "/api/expenses", "/api/parties", "/api/journal",
                 "/api/trial-balance", "/api/summary"):
        r = guest.get(path)
        assert r.status_code == 200, (path, r.status_code, r.text)


def test_a_write_from_the_guest_is_refused_with_a_reason_and_a_request_id():
    guest = _guest()
    r = guest.post("/api/invoices", json=INVOICE)
    assert r.status_code == 403, r.text
    body = r.json()
    assert body["error"] == "read_only_demo", body
    assert body["request_id"], body
    assert body["message_en"], "the refusal has to explain itself in English too"
    assert r.headers.get("X-Demo-Read-Only") == "1", dict(r.headers)


def test_every_write_route_refuses_the_guest():
    guest = _guest()
    calls = [
        ("post", "/api/parties", {"name": "x", "kind": "customer", "phone": ""}),
        ("delete", "/api/parties/1", None),
        ("post", "/api/invoices", INVOICE),
        ("delete", "/api/invoices/1", None),
        ("post", "/api/invoices/1/payments", {"date": "2026-11-02", "amount": 10.0}),
        ("post", "/api/expenses", {"date": "2026-11-02", "category": "إيجار", "amount": 10.0}),
        ("delete", "/api/expenses/1", None),
        ("post", "/api/starter-data", None),
    ]
    for method, path, payload in calls:
        r = getattr(guest, method)(path, json=payload) if payload is not None else getattr(guest, method)(path)
        assert r.status_code == 403, (method, path, r.status_code, r.text)
        assert r.json()["error"] == "read_only_demo", (method, path, r.text)


def test_an_ordinary_account_can_still_write():
    owner = _account(_client(), OWNER_EMAIL, OWNER_PASSWORD)
    party = _party_id(owner)
    r = owner.post("/api/invoices", json={**INVOICE, "party_id": party})
    assert r.status_code == 201, r.text
    assert owner.delete("/api/invoices/%d" % r.json()["id"]).status_code in (200, 204)


def test_the_guest_cannot_change_what_the_next_visitor_sees():
    owner = _account(_client(), OWNER_EMAIL, OWNER_PASSWORD)
    before = _guest().get("/api/invoices").json()
    guest = _guest()
    guest.post("/api/invoices", json=INVOICE)
    guest.delete("/api/invoices/%d" % (before[0]["id"] if before else 1))
    after = _guest().get("/api/invoices").json()
    assert after == before, "the guest's books changed under it"


def test_the_guard_reports_itself_on_a_public_endpoint():
    """The status page shows this answer, so the claim is the guard's output, not a typed sentence."""
    client = _account(_client(), GUEST_EMAIL, GUEST_PASSWORD)
    r = client.get("/api/demo/guest-check")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["demo_account"] == GUEST_EMAIL, body
    assert body["readOnly"] is True, body
    assert body["writeStatus"] == 403 and body["error"] == "read_only_demo", body
    assert body["header"] == "X-Demo-Read-Only: 1", body


def test_the_guest_check_needs_no_session():
    assert _client().get("/api/demo/guest-check").status_code == 200
