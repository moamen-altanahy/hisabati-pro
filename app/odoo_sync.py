"""Pull posted customer invoices and their journal entries out of Odoo.

Direction: Odoo -> hisabati. One client (app/odoo_client.py, the same file the other two
projects vendor), one mapping, idempotent by Odoo move id, so running the sync twice never
duplicates an invoice or an entry.

Run it from the app:  POST /api/odoo/sync   (admin token, like every other write)
Run it from a shell:  python -m app.odoo_sync --email you@example.com
"""
from __future__ import annotations

import argparse
import os
from datetime import date

from . import accounting as acc
from . import db
from .odoo_client import OdooClient, OdooConfig, OdooError

# Odoo account_type -> the code in hisabati's chart (app/accounting.py CHART).
# Mapped by type, not by account number, because every Odoo database numbers its own chart.
ACCOUNT_TYPE_MAP = {
    "asset_receivable": "1020",   # العملاء — ذمم مدينة
    "liability_payable": "2010",
    "asset_cash": "1010",
    "asset_bank": "1010",
    "liability_current": "2020",  # ضريبة قيمة مضافة مستحقة
    "income": "4010",
    "expense": "5010",
    "expense_direct_cost": "5010",
}

LINKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS odoo_links(
  external_id TEXT PRIMARY KEY,
  local_kind TEXT NOT NULL,
  local_id INTEGER NOT NULL,
  synced_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


class SyncError(RuntimeError):
    pass


def _ensure_links_table(con):
    con.execute(LINKS_SCHEMA)


def _linked(con, external_id):
    row = con.execute("SELECT local_id FROM odoo_links WHERE external_id = ?", (external_id,)).fetchone()
    return row["local_id"] if row else None


def _link(con, external_id, kind, local_id):
    con.execute(
        "INSERT INTO odoo_links(external_id, local_kind, local_id) VALUES(?,?,?)",
        (external_id, kind, local_id),
    )


def _party(con, user_id, name):
    row = con.execute(
        "SELECT id FROM parties WHERE user_id = ? AND name = ? AND kind = 'customer'",
        (user_id, name),
    ).fetchone()
    if row:
        return row["id"]
    cur = con.execute(
        "INSERT INTO parties(user_id, name, kind, phone) VALUES(?,?,'customer','')",
        (user_id, name),
    )
    return cur.lastrowid


def map_lines(move_lines, account_types=None):
    """Odoo move lines -> hisabati journal lines [(code, debit, credit)], or a loud error.

    account_types maps an Odoo account id to its account_type. It is passed in because a
    many2one field only carries the id and the display name, never the type.
    """
    account_types = account_types or {}
    lines = []
    for line in move_lines:
        account_id = (line.get("account_id") or [None, None])[0]
        account_type = account_types.get(account_id)
        code = ACCOUNT_TYPE_MAP.get(account_type)
        if code is None:
            raise SyncError(
                f"Odoo account {line.get('account_id')} has type {account_type!r}, which this sync "
                "does not map to a hisabati account; add it to ACCOUNT_TYPE_MAP rather than guessing"
            )
        balance = round(float(line.get("balance") or 0.0) * 100)
        lines.append((code, max(balance, 0), max(-balance, 0)))
    debits = sum(l[1] for l in lines)
    credits = sum(l[2] for l in lines)
    if debits != credits:
        raise SyncError(
            f"Odoo move lines do not balance after conversion to piastres: "
            f"debit {debits} vs credit {credits} over {len(lines)} lines "
            f"({', '.join(f'{c}:{d}/{cr}' for c, d, cr in lines)})"
        )
    return lines


def fetch_posted_invoices(client, since=None):
    domain = [("move_type", "=", "out_invoice"), ("state", "=", "posted")]
    if since:
        domain.append(("invoice_date", ">=", since))
    moves = client.search_read(
        "account.move", domain,
        ["name", "ref", "invoice_date", "amount_untaxed", "amount_tax", "amount_total",
         "partner_id", "invoice_line_ids", "move_type", "state"],
        order="invoice_date, id",
    )
    for move in moves:
        # every line of the move; the decorative ones (section titles, notes, payment terms)
        # are dropped here rather than in the domain, because filtering on display_type in the
        # domain silently returned nothing and left entries with no lines at all
        move["lines"] = [
            line for line in client.search_read(
                "account.move.line",
                [("move_id", "=", move["id"])],
                ["account_id", "balance", "debit", "credit", "name", "display_type"],
            )
            # Odoo 18 tags product lines display_type='product' and tax lines 'tax', so only
            # the decorative types are dropped; keeping just False/None dropped every line
            # only section titles and notes are decorative. A "payment_term" line is the
            # receivable line itself on an invoice with payment terms: dropping it left the
            # entry with credits only, which is why the balance check kept failing.
            if line.get("display_type") not in ("line_section", "line_note")
        ]
    return moves


def sync_invoices(con, user_id, client, since=None, force=False):
    """Upsert posted Odoo invoices into hisabati. Returns a small report dict."""
    _ensure_links_table(con)
    report = {"seen": 0, "created": 0, "skipped": 0, "errors": []}
    account_types = {
        row["id"]: row["account_type"]
        for row in client.search_read("account.account", [], ["account_type"])
    }
    for move in fetch_posted_invoices(client, since=since):
        report["seen"] += 1
        external_id = f"account.move:{move['id']}"
        if _linked(con, external_id) and not force:
            report["skipped"] += 1
            continue
        try:
            partner_name = (move.get("partner_id") or [None, "Odoo customer"])[1]
            party_id = _party(con, user_id, partner_name)
            net = acc.to_cents(move["amount_untaxed"])
            vat = acc.to_cents(move["amount_tax"])
            if net <= 0:
                report["skipped"] += 1
                continue
            number = move.get("name") or f"ODOO-{move['id']}"
            # Odoo can hold two moves with the same number (different journals or sequences),
            # and this app keeps one invoice per number, so the second one is linked and skipped
            # instead of failing the whole sync on a unique constraint
            already = con.execute(
                "SELECT id FROM invoices WHERE user_id = ? AND number = ?", (user_id, number)
            ).fetchone()
            if already:
                _link(con, external_id, "invoice", already["id"])
                report["skipped"] += 1
                continue
            inv_date = move.get("invoice_date") or date.today().isoformat()
            cur = con.execute(
                "INSERT INTO invoices(user_id, number, type, party_id, date, description, net_cents, vat_cents)"
                " VALUES(?,?,'sale',?,?,?,?,?)",
                (user_id, number, party_id, inv_date, (move.get("ref") or "")[:200], net, vat),
            )
            inv_id = cur.lastrowid
            try:
                # the journal entry comes from Odoo's own move lines, not a recomputation here
                lines = map_lines(move["lines"], account_types)
                if not lines:
                    raise SyncError("Odoo returned no usable lines for this invoice")
                acc.post(con, user_id, inv_date, "فاتورة " + number, "odoo_move", move["id"], lines)
            except Exception:
                # leave nothing half-imported: without this, a failed entry leaves an invoice
                # behind and the next run imports the same invoice a second time
                con.execute("DELETE FROM invoices WHERE id = ?", (inv_id,))
                raise
            _link(con, external_id, "invoice", inv_id)
            report["created"] += 1
        except (SyncError, OdooError, ValueError) as exc:
            report["errors"].append(f"{move.get('name') or move['id']}: {exc}")
    return report


def run_for_email(email, since=None, force=False):
    con = db.connect()
    try:
        row = con.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if not row:
            raise SystemExit(f"no hisabati user with email {email}")
        client = OdooClient(OdooConfig.from_env())
        return sync_invoices(con, row["id"], client, since=since, force=force)
    finally:
        con.close()


def main():
    parser = argparse.ArgumentParser(description="Pull posted invoices from Odoo into hisabati")
    parser.add_argument("--email", required=True, help="the hisabati user that receives the invoices")
    parser.add_argument("--since", default=None, help="only invoices dated on or after this YYYY-MM-DD")
    parser.add_argument("--force", action="store_true", help="re-import invoices already linked")
    args = parser.parse_args()
    if not OdooConfig.available():
        raise SystemExit("set ODOO_URL, ODOO_DB, ODOO_LOGIN and ODOO_PASSWORD first")
    print(run_for_email(args.email, since=args.since, force=args.force))


if __name__ == "__main__":
    main()
