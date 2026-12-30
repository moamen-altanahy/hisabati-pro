"""Visitor accounts: a stranger gets their own books for one visit, then they are gone.

The shared guest account is read-only on purpose, so every visitor sees the same books and nobody
can spoil them for the next person. That is honest but it is not "try it". A visitor account is a
real account, seeded with the same starter records, that belongs to one visit:

- the address is visitor-<epoch in base36>@visitor.local, so expiry needs no extra table;
- it is deleted on Exit, and swept when a later visitor arrives if it is older than two hours;
- business rows cascade with the user (every table references users(id) ON DELETE CASCADE);
- nobody is told its password, so it cannot be signed into as a normal account.
"""
from __future__ import annotations

import secrets
import time

TTL_HOURS = 2
PREFIX = "visitor-"
DOMAIN = "@visitor.local"
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def _b36(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = _B36[r] + out
    return out or "0"


def is_visitor(email: str | None) -> bool:
    email = (email or "").lower()
    return email.startswith(PREFIX) and email.endswith(DOMAIN)


def started(email: str) -> float:
    """The creation time carried in the address: visitor-<epoch base36>_<random>@visitor.local."""
    try:
        return int(email.split("@")[0][len(PREFIX):].split("_")[0], 36)
    except (IndexError, ValueError):
        return 0.0


def new_email() -> str:
    # Two visitors arriving in the same second must not collide on the unique address.
    return PREFIX + _b36(int(time.time())) + "_" + secrets.token_hex(3) + DOMAIN


def sweep(con) -> int:
    """Delete visitor accounts older than the window. Their rows cascade."""
    cutoff = time.time() - TTL_HOURS * 3600
    rows = con.execute("SELECT id, email FROM users WHERE email LIKE ?", (PREFIX + "%" + DOMAIN,)).fetchall()
    removed = 0
    for row in rows:
        if started(row["email"]) and started(row["email"]) < cutoff:
            con.execute("DELETE FROM users WHERE id = ?", (row["id"],))
            removed += 1
    return removed


def create(con, hash_pw, seed) -> int:
    """A real account with the starter records in it. Returns the new user id."""
    salt = secrets.token_hex(16)
    password = secrets.token_urlsafe(24)
    cur = con.execute(
        "INSERT INTO users(email,name,pw_hash,salt) VALUES(?,?,?,?)",
        (new_email(), "Visitor books", hash_pw(password, salt), salt),
    )
    uid = cur.lastrowid
    seed(con, uid)
    return uid


def clear(con, uid: int) -> None:
    """Empty the books but keep the account: the reset button."""
    for table in ("payments", "expenses", "journal_lines", "journal_entries", "invoices", "parties"):
        try:
            con.execute(f"DELETE FROM {table} WHERE user_id = ?", (uid,))
        except Exception:
            continue


def remove(con, uid: int) -> None:
    con.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
    con.execute("DELETE FROM users WHERE id = ?", (uid,))
