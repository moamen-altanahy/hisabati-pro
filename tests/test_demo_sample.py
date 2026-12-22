"""The public sample endpoint: no token, no writes, and never another account's rows.

Item 1 asks a visitor to see a real database behind a real API. Every other data route here needs a
login, so /api/demo/sample answers without one. These tests hold the three promises that matter: no
token needed, nothing written, and only the seeded account's rows ever leave the database.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

SEED_EMAIL = "seed@hisabati.example"


def _client():
    from app import db

    db.init()
    from app.main import app

    return TestClient(app)


def _counts():
    from app import db

    con = db.connect()
    try:
        return {t: con.execute("SELECT COUNT(*) AS n FROM " + t).fetchone()["n"]
                for t in ("users", "parties", "invoices", "payments", "journal_entries", "journal_lines")}
    finally:
        con.close()


def test_it_answers_without_a_token():
    r = _client().get("/api/demo/sample")
    assert r.status_code == 200, r.status_code
    body = r.json()
    assert {"total", "rows"} <= set(body), body
    assert isinstance(body["rows"], list), body["rows"]


def test_it_writes_nothing():
    client = _client()
    before = _counts()
    for _ in range(3):
        client.get("/api/demo/sample")
    assert _counts() == before


def test_it_never_answers_with_another_accounts_rows():
    from app import db

    con = db.connect()
    try:
        other = con.execute(
            "INSERT INTO users(email, name, pw_hash, salt) VALUES (?,?,?,?)",
            ("not-the-seed-account@example.com", "Someone", "x", "y"),
        ).lastrowid
        party = con.execute(
            "INSERT INTO parties(user_id, name, kind, phone) VALUES (?,?,?,'')",
            (other, "عميل حقيقي", "customer"),
        ).lastrowid
        con.execute(
            "INSERT INTO invoices(user_id, number, type, party_id, date, description, net_cents, vat_cents)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (other, "PRIVATE-1", "sale", party, "2026-12-01", "خاص", 500000, 70000),
        )
    finally:
        con.close()

    body = _client().get("/api/demo/sample").json()
    assert all(row.get("number") != "PRIVATE-1" for row in body["rows"]), body["rows"]


def test_the_short_path_answers_the_same_rows():
    """/api/sample is the path a reader guesses first; it must not answer 404 while the data is there."""
    client = _client()
    long_path = client.get("/api/demo/sample").json()
    short_path = client.get("/api/sample").json()
    assert short_path == long_path, (short_path, long_path)


def test_the_seed_script_that_fills_the_account_is_in_the_repository():
    """The status page claims a seed script; a claim with no script behind it is the thing to avoid."""
    from pathlib import Path

    script = Path(__file__).resolve().parent.parent / "scripts" / "seed.py"
    assert script.exists(), "scripts/seed.py is missing"
    text = script.read_text(encoding="utf-8")
    assert SEED_EMAIL in text, "the seed script does not create the account the sample endpoint reads"
