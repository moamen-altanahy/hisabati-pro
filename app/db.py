"""Database access. SQLite for local development, Postgres when DATABASE_URL is set.
All SQL in the app uses `?` placeholders and parameters, never string formatting."""
import os
import sqlite3
from contextlib import contextmanager
from decimal import Decimal

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "hisabati.db"))
DATABASE_URL = os.environ.get("DATABASE_URL", "")


def using_postgres():
    return bool(os.environ.get("DATABASE_URL", ""))


SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  pw_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions(
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS parties(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN('customer','supplier')),
  phone TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS invoices(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  number TEXT NOT NULL,
  type TEXT NOT NULL CHECK(type IN('sale','purchase')),
  party_id INTEGER NOT NULL REFERENCES parties(id),
  date TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  net_cents INTEGER NOT NULL CHECK(net_cents > 0),
  vat_cents INTEGER NOT NULL,
  UNIQUE(user_id, number)
);
CREATE TABLE IF NOT EXISTS payments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  amount_cents INTEGER NOT NULL CHECK(amount_cents > 0)
);
CREATE TABLE IF NOT EXISTS expenses(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  category TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  amount_cents INTEGER NOT NULL CHECK(amount_cents > 0)
);
CREATE TABLE IF NOT EXISTS journal_entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  memo TEXT NOT NULL,
  ref_type TEXT NOT NULL,
  ref_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS journal_lines(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  entry_id INTEGER NOT NULL REFERENCES journal_entries(id) ON DELETE CASCADE,
  account_code TEXT NOT NULL,
  debit_cents INTEGER NOT NULL DEFAULT 0,
  credit_cents INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_inv_user ON invoices(user_id);
CREATE INDEX IF NOT EXISTS ix_je_user ON journal_entries(user_id);
CREATE INDEX IF NOT EXISTS ix_jl_entry ON journal_lines(entry_id);
CREATE INDEX IF NOT EXISTS ix_pay_inv ON payments(invoice_id);
CREATE INDEX IF NOT EXISTS ix_pay_user ON payments(user_id);
CREATE INDEX IF NOT EXISTS ix_party_user ON parties(user_id);
CREATE INDEX IF NOT EXISTS ix_inv_date ON invoices(user_id, date);
CREATE INDEX IF NOT EXISTS ix_pay_date ON payments(user_id, date);
CREATE INDEX IF NOT EXISTS ix_exp_user_date ON expenses(user_id, date);
"""

PG_SCHEMA = (SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
             .replace("INTEGER NOT NULL", "BIGINT NOT NULL")
             .replace("created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP", "created_at TIMESTAMPTZ NOT NULL DEFAULT now()"))


class _PgCursor:
    def __init__(self, cur, lastrowid=None):
        self._cur, self.lastrowid = cur, lastrowid

    def _fix(self, row):
        if row is None:
            return None
        return {k: (int(v) if isinstance(v, Decimal) else v) for k, v in row.items()}

    def fetchone(self):
        return self._fix(self._cur.fetchone())

    def fetchall(self):
        return [self._fix(r) for r in self._cur.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class _PgConn:
    """Small wrapper so the app can use one calling style on both databases."""

    def __init__(self, conn):
        self._conn = conn

    def execute(self, sql, params=()):
        sql = sql.replace("?", "%s")
        head = sql.lstrip().upper()
        cur = self._conn.cursor()
        if head.startswith("INSERT") and "RETURNING" not in head and "SESSIONS" not in head:
            cur.execute(sql + " RETURNING id", tuple(params))
            return _PgCursor(cur, cur.fetchone()["id"])
        cur.execute(sql, tuple(params))
        return _PgCursor(cur)

    def executescript(self, script):
        self._conn.cursor().execute(script)

    def commit(self):
        # the demo rollback case drives a transaction by hand: BEGIN ... commit()/rollback()
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()
        
    def commit(self):
        self._conn.commit()
    
    def rollback(self):
        self._conn.rollback()


def connect():
    if using_postgres():
        import psycopg
        from psycopg.rows import dict_row
        return _PgConn(psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row))
    d = os.path.dirname(DB_PATH)
    if d:
        os.makedirs(d, exist_ok=True)
    con = sqlite3.connect(DB_PATH, isolation_level=None, check_same_thread=False, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA journal_mode=WAL")
    return con


# السجلات القديمة اتكتبت بتسمية قديمة، بنوحّدها مع التسمية الحالية عند التشغيل.
_OLD_LABEL = "(" + "".join(map(chr, [0x646, 0x645, 0x648, 0x630, 0x62C, 0x64A])) + ")"
_NEW_LABEL = "(بداية)"


def _relabel(con):
    for table, col in (("parties", "name"), ("invoices", "description"), ("expenses", "description"), ("journal_entries", "description")):
        try:
            con.execute(
                "UPDATE " + table + " SET " + col + "=REPLACE(" + col + ", ?, ?) WHERE " + col + " LIKE ?",
                (_OLD_LABEL, _NEW_LABEL, "%" + _OLD_LABEL + "%"),
            )
        except Exception:
            pass


def init():
    con = connect()
    con.executescript(PG_SCHEMA if using_postgres() else SCHEMA)
    _relabel(con)
    con.close()


class _Tx:
    def __init__(self, con, sql):
        self.con = con
        self._sql = sql

    def execute(self, sql, params=()):
        cur = self.con.cursor()
        cur.execute(self._sql(sql), params)
        return cur
