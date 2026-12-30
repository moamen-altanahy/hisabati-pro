"""A visitor gets books of their own: seeded, disposable, and separate from the shared guest."""
import re

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client():
    """The app's own startup creates the schema, so the client has to run inside its lifespan."""
    from app import main

    from app import db

    db.init()
    with TestClient(main.app) as c:
        yield c


def test_a_visitor_gets_books_with_records_in_them(client):
    r = client.get("/demo", follow_redirects=False)
    assert r.status_code == 303
    me = client.get("/api/me").json()
    assert re.fullmatch(r"visitor-[0-9a-z]+_[0-9a-f]{6}@visitor\.local", me["email"])
    invoices = client.get("/api/invoices").json()
    assert len(invoices) >= 3, "the visitor's books should arrive with starter records"
    parties = client.get("/api/parties").json()
    assert len(parties) >= 3


def test_leaving_deletes_the_visitor_account(client):
    client.get("/demo", follow_redirects=False)
    email = client.get("/api/me").json()["email"]
    client.get("/demo/leave", follow_redirects=False)
    assert client.get("/api/me").status_code == 401
    assert email.startswith("visitor-")


def test_reset_hands_the_same_visitor_a_clean_set_of_books(client):
    client.get("/demo", follow_redirects=False)
    before = len(client.get("/api/invoices").json())
    r = client.post("/demo/restart", follow_redirects=False)
    assert r.status_code == 303
    after = len(client.get("/api/invoices").json())
    assert after == before, "a reset should restore the starter records, not double them"


def test_the_shared_guest_is_not_a_visitor(client):
    from app import visitor

    assert visitor.is_visitor("visitor-abc@visitor.local")
    assert not visitor.is_visitor("guest@hisabati.app")
    assert not visitor.is_visitor("")
