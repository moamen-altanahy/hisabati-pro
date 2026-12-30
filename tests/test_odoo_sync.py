"""The Odoo sync against a REAL Odoo instance.

Skipped unless ODOO_URL/ODOO_DB/ODOO_LOGIN/ODOO_PASSWORD point at a running Odoo 18, so a local
run is quiet and CI (the odoo:18 container) is where these actually prove the sync. The test
creates its own posted invoice inside Odoo, pulls it into a fresh hisabati database, and checks
the invoice row and the journal entry against what Odoo says.
"""
import os
import uuid

import pytest

from app.odoo_client import OdooClient, OdooConfig, OdooError

pytestmark = [
    pytest.mark.odoo,
    pytest.mark.skipif(not OdooConfig.available(), reason="no live Odoo configured (ODOO_* env)"),
]


@pytest.fixture()
def con(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "odoo-sync.db"))
    from app import db

    db.init()
    connection = db.connect()
    email = "odoo-" + uuid.uuid4().hex[:8] + "@test.local"
    connection.execute(
        "INSERT INTO users(email, name, pw_hash, salt) VALUES(?,'Odoo Sync Test','x','y')", (email,)
    )
    user_id = connection.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]
    yield connection, user_id
    connection.close()


@pytest.fixture()
def client():
    return OdooClient(OdooConfig.from_env())


@pytest.fixture()
def odoo_invoice(client):
    """A posted customer invoice in the live Odoo, with 14% VAT on 1,000."""
    ref = "hisabati-sync-" + uuid.uuid4().hex[:8]
    partner_id = client.create("res.partner", {"name": "Sync Test Customer " + ref, "ref": ref})
    journal = client.search_read("account.journal", [("type", "=", "sale")], ["id"], limit=1)[0]["id"]
    tax = client.search_read("account.tax", [("amount", "=", 14.0), ("type_tax_use", "=", "sale")], ["id"], limit=1)
    tax_ids = [(6, 0, [tax[0]["id"]])] if tax else [(5, 0, 0)]
    move_id = client.create("account.move", {
        "move_type": "out_invoice",
        "partner_id": partner_id,
        "journal_id": journal,
        "invoice_date": "2026-12-01",
        "invoice_line_ids": [(0, 0, {"name": "Sync test line", "quantity": 1, "price_unit": 1000.0,
                                     "tax_ids": tax_ids})],
    })
    client.post("account.move", [move_id])
    move = client.read("account.move", [move_id], ["name", "amount_untaxed", "amount_tax", "amount_total"])[0]
    yield {"id": move_id, "partner_id": partner_id, **move}
    client.execute("account.move", "button_draft", [[move_id]])
    client.unlink("account.move", [move_id])
    client.unlink("res.partner", [partner_id])





def test_sync_imports_the_invoice_and_its_journal_entry(con, client, odoo_invoice):
    from app import odoo_sync

    connection, user_id = con
    report = odoo_sync.sync_invoices(connection, user_id, client)
    assert report["errors"] == []
    assert report["created"] >= 1

    invoice = connection.execute(
        "SELECT * FROM invoices WHERE number = ?", (odoo_invoice["name"],)
    ).fetchone()
    assert invoice is not None
    assert invoice["type"] == "sale"
    assert invoice["net_cents"] == round(odoo_invoice["amount_untaxed"] * 100)
    assert invoice["vat_cents"] == round(odoo_invoice["amount_tax"] * 100)

    entry = connection.execute(
        "SELECT * FROM journal_entries WHERE ref_type='odoo_move' AND ref_id=?", (odoo_invoice["id"],)
    ).fetchone()
    assert entry is not None, "the journal entry must come from the Odoo move"
    lines = connection.execute("SELECT * FROM journal_lines WHERE entry_id=?", (entry["id"],)).fetchall()
    assert len(lines) >= 2
    debit = sum(l["debit_cents"] for l in lines)
    credit = sum(l["credit_cents"] for l in lines)
    assert debit == credit == round(odoo_invoice["amount_total"] * 100)


def test_second_run_does_not_duplicate(con, client, odoo_invoice):
    from app import odoo_sync

    connection, user_id = con
    first = odoo_sync.sync_invoices(connection, user_id, client)
    assert first["created"] >= 1
    second = odoo_sync.sync_invoices(connection, user_id, client)
    assert second["created"] == 0
    assert second["skipped"] >= 1
    # one link per Odoo move: the invoice number is not a safe key here, because Odoo can reuse
    # a sequence number after a move is deleted, which is exactly what the fixture teardown does
    links = connection.execute(
        "SELECT COUNT(*) AS n FROM odoo_links WHERE external_id = ?",
        (f"account.move:{odoo_invoice['id']}",),
    ).fetchone()["n"]
    assert links == 1


def test_unmapped_account_type_fails_loudly():
    from app import odoo_sync

    with pytest.raises(odoo_sync.SyncError):
        odoo_sync.map_lines([{"account_id": [1, "asset_fixed"], "balance": 10.0}])


def test_wrong_password_is_refused():
    config = OdooConfig.from_env()
    config.password = "definitely-not-the-password"
    with pytest.raises(OdooError):
        OdooClient(config).uid
