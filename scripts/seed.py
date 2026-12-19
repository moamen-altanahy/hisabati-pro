"""Load a starting set of books for one account, and print what every table now holds.

    python scripts/seed.py

The account is created if it does not exist. The data is the same starting set the app offers at
/api/starter-data, so a visitor and a reviewer see the same books. Running it twice is safe.
"""
import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db, main as app_main  # noqa: E402

EMAIL = os.environ.get("SEED_EMAIL", "seed@hisabati.example")
PASSWORD = os.environ.get("SEED_PASSWORD", "starter-account-2026")


def seed():
    db.init()  # creates the tables when the database is new
    con = db.connect()
    try:
        row = con.execute("SELECT id FROM users WHERE email = ?", (EMAIL,)).fetchone()
        if row:
            uid = row["id"]
        else:
            salt = secrets.token_hex(16)
            uid = con.execute(
                "INSERT INTO users(email, name, pw_hash, salt) VALUES (?, ?, ?, ?)",
                (EMAIL, "Seed account", app_main.hash_pw(PASSWORD, salt), salt),
            ).lastrowid
        for table in ("journal_lines", "journal_entries", "payments", "invoices", "expenses", "parties"):
            try:
                con.execute("DELETE FROM " + table + " WHERE user_id = ?", (uid,))
            except Exception:  # noqa: BLE001
                pass
        ids = []
        for name, kind in app_main.STARTER_PARTIES:
            ids.append(con.execute(
                "INSERT INTO parties(user_id, name, kind, phone) VALUES(?,?,?,'')",
                (uid, name + " (بداية)", kind)).lastrowid)
        c = app_main.acc.to_cents
        app_main.create_invoice_row(con, uid, "sale", ids[0], "2026-11-02", "أجهزة مطبخ — طلب جملة (بداية)", c(120000), c(136800))
        app_main.create_invoice_row(con, uid, "sale", ids[1], "2026-11-06", "أدوات منزلية (بداية)", c(64500), c(73530))
        app_main.create_invoice_row(con, uid, "purchase", ids[2], "2026-11-04", "بضاعة — دفعة نوفمبر (بداية)", c(62000), c(70680))
        app_main.create_invoice_row(con, uid, "purchase", ids[3], "2026-11-13", "خامات تغليف (بداية)", c(24400), c(27816))
        app_main.create_expense_row(con, uid, "2026-11-01", "إيجار", "إيجار المخزن والمكتب (بداية)", c(15000))
        app_main.create_expense_row(con, uid, "2026-11-05", "رواتب وأجور", "رواتب (بداية)", c(38000))
        return uid
    finally:
        con.close()


def counts():
    con = db.connect()
    try:
        rows = con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY 1").fetchall()
        return [(row["name"], con.execute('SELECT COUNT(*) AS n FROM "' + row["name"] + '"').fetchone()["n"]) for row in rows if not row["name"].startswith("demo_")]
    finally:
        con.close()


if __name__ == "__main__":
    uid = seed()
    print(f"seeded account {EMAIL} (id {uid})")
    for name, n in counts():
        print(f"  {name}: {n} rows")
