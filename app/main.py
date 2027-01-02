import hashlib
import hmac
import mimetypes
import os
from pathlib import Path
from contextlib import contextmanager
import re
import secrets
from datetime import date as _date
from datetime import datetime, timezone

import time
from collections import defaultdict, deque

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import demo
from . import visitor
from . import portfolio_kit
from . import perf
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, Field

from . import accounting as acc
from . import db

STATIC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
COOKIE = "hp_session"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

app = FastAPI(
    title="Hisabati Pro API",
    version="1.0.0",
    description="Arabic accounting API: customers/suppliers, invoices with 14% VAT, payments, "
                "double-entry journal, trial balance and profit figures. All amounts in responses are integer "
                "piastres (`*_cents`); request amounts are in pounds. Authentication is a session cookie "
                "set by `/api/register` or `/api/login`.")


# Fluid CPU is spent on every request that reaches a function. The portfolio and our own monitors
# ask these two endpoints the same question over and over, and the answer is the same for minutes,
# so let the edge answer it instead of waking a function: a cached response is no CPU at all.
_CACHEABLE = ("/api/status", "/api/health")


@app.middleware("http")
async def cache_the_status_answers(request, call_next):
    response = await call_next(request)
    if request.method == "GET" and request.url.path in _CACHEABLE and response.status_code == 200:
        response.headers["Cache-Control"] = "public, s-maxage=300, stale-while-revalidate=600"
    return response

# ------------------------------------------------------------------ errors + rate limit
WRITE_LIMIT = int(os.environ.get("WRITE_LIMIT_PER_MIN", "60"))
AUTH_LIMIT = int(os.environ.get("AUTH_LIMIT_PER_MIN", "10"))
_hits = defaultdict(deque)


def _limited(key, limit):
    now = time.monotonic()
    q = _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= limit:
        return True
    q.append(now)
    return False


@app.middleware("http")
async def request_context(request: Request, call_next):
    """Labels every response with an id and the time it took, and sets the security headers once."""
    incoming = request.headers.get("x-request-id", "")
    request.state.request_id = incoming if 0 < len(incoming) <= 128 else secrets.token_hex(16)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Response-Time-ms"] = "%d" % ((time.perf_counter() - started) * 1000)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    # Everything the app renders is its own, plus the Swagger bundle it loads from jsDelivr.
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data:; "
        "connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
    )
    if os.environ.get("COOKIE_SECURE", "0") == "1":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.url.path.startswith("/api/"):
        ip = request.client.host if request.client else "?"
        is_auth = request.url.path in ("/api/login", "/api/register")
        tok = request.cookies.get(COOKIE, "")
        key = ("auth", ip) if is_auth else ("write", tok or ip)
        if _limited(key, AUTH_LIMIT if is_auth else WRITE_LIMIT):
            return JSONResponse({"error": "rate_limited", "message": "طلبات كثيرة، حاول بعد دقيقة"},
                                status_code=429, headers={"Retry-After": "60"})
    return await call_next(request)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    return JSONResponse({"error": "http_%d" % exc.status_code, "message": str(exc.detail),
                         "request_id": getattr(request.state, "request_id", None)}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    details = [{"field": ".".join(str(x) for x in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"error": "validation_error", "message": "بيانات غير صالحة", "details": details}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    return JSONResponse({"error": "server_error", "message": "حصل خطأ غير متوقع",
                         "request_id": getattr(request.state, "request_id", None)}, status_code=500)


@app.on_event("startup")
def _startup():
    db.init()


def get_con():
    con = db.connect()
    try:
        yield con
    finally:
        con.close()


# ------------------------------------------------------------------ auth
def hash_pw(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def current_user(request: Request, con=Depends(get_con)):
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "يجب تسجيل الدخول")
    row = con.execute(
        "SELECT u.id, u.email, u.name FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ?",
        (token,)).fetchone()
    if not row:
        raise HTTPException(401, "انتهت الجلسة، سجّل الدخول من جديد")
    return dict(row)


# ------------------------------------------------------------------ the shared demo account
# The credentials published on the portfolio homepage sign a visitor into one shared account. If it
# were writable, the first visitor to add or delete an invoice would change what every later visitor
# sees, and the numbers on the case study would stop matching the app. So it reads everything and
# writes nothing, and the refusal says why in both languages instead of looking like a broken page.
GUEST_EMAILS = {e.strip().lower() for e in os.environ.get("GUEST_EMAILS", "guest@hisabati.app").split(",") if e.strip()}


class ReadOnlyDemo(Exception):
    """A visitor is signed in to the shared demo account: reading is fine, writing is not."""


@app.exception_handler(ReadOnlyDemo)
async def read_only_demo(request: Request, exc: ReadOnlyDemo):
    return JSONResponse(
        {
            "error": "read_only_demo",
            "message": "حساب العرض المشترك للقراءة فقط، عشان الأرقام تفضل هي هي لكل زائر. اعمل حساب مجاني لتجربة الإضافة والحذف.",
            "message_en": ("The shared demo account is read-only, so every visitor sees the same books. "
                           "Create a free account to try adding and deleting."),
            "hint": "POST /api/register",
            "request_id": getattr(request.state, "request_id", None),
        },
        status_code=403,
        headers={"X-Demo-Read-Only": "1"},
    )


def writable_user(user=Depends(current_user)):
    """The account a write is allowed to change: any account except the shared demo one."""
    if str(user.get("email", "")).lower() in GUEST_EMAILS:
        raise ReadOnlyDemo()
    return user


class Register(BaseModel):
    email: str = Field(min_length=5, max_length=120)
    name: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=128)


class Login(BaseModel):
    email: str
    password: str


def _start_session(con, response, user_id):
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO sessions(token,user_id) VALUES(?,?)", (token, user_id))
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=60 * 60 * 24 * 14,
                        secure=os.environ.get("COOKIE_SECURE", "0") == "1")


@app.post("/api/register")
def register(body: Register, response: Response, con=Depends(get_con)):
    email = body.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(422, "البريد الإلكتروني غير صالح")
    if con.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
        raise HTTPException(409, "البريد مسجّل بالفعل")
    salt = secrets.token_hex(16)
    cur = con.execute("INSERT INTO users(email,name,pw_hash,salt) VALUES(?,?,?,?)",
                      (email, body.name.strip(), hash_pw(body.password, salt), salt))
    _start_session(con, response, cur.lastrowid)
    return {"email": email, "name": body.name.strip()}


@app.post("/api/login")
def login(body: Login, response: Response, con=Depends(get_con)):
    email = body.email.strip().lower()
    row = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    ok = row is not None and hmac.compare_digest(row["pw_hash"], hash_pw(body.password, row["salt"]))
    if not ok:
        raise HTTPException(401, "البريد أو كلمة المرور غير صحيحة")
    _start_session(con, response, row["id"])
    return {"email": row["email"], "name": row["name"]}


@app.post("/api/logout")
def logout(request: Request, response: Response, con=Depends(get_con)):
    token = request.cookies.get(COOKIE)
    if token:
        con.execute("DELETE FROM sessions WHERE token = ?", (token,))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(current_user)):
    return user


# ------------------------------------------------------------------ helpers
def _check_date(d: str) -> str:
    if not DATE_RE.match(d):
        raise HTTPException(422, "التاريخ يجب أن يكون بصيغة YYYY-MM-DD")
    try:
        _date.fromisoformat(d)
    except ValueError:
        raise HTTPException(422, "تاريخ غير صالح")
    return d


def _money(v, field="المبلغ") -> int:
    try:
        c = acc.to_cents(v)
    except Exception:
        raise HTTPException(422, field + " غير صالح")
    if c <= 0:
        raise HTTPException(422, field + " يجب أن يكون أكبر من صفر")
    return c


def _invoice_rows(con, user_id, invoice_id=None):
    sql = """SELECT i.id, i.number, i.type, i.party_id, p.name AS party_name, i.date, i.description,
                    i.net_cents, i.vat_cents,
                    COALESCE(pm.paid, 0) AS paid_cents
             FROM invoices i JOIN parties p ON p.id = i.party_id
             LEFT JOIN (SELECT invoice_id, SUM(amount_cents) AS paid FROM payments WHERE user_id = ? GROUP BY invoice_id) pm
                    ON pm.invoice_id = i.id
             WHERE i.user_id = ?"""
    args = [user_id, user_id]
    if invoice_id is not None:
        sql += " AND i.id = ?"
        args.append(invoice_id)
    sql += " ORDER BY i.date DESC, i.id DESC"
    out = []
    for r in con.execute(sql, args).fetchall():
        d = dict(r)
        d["total_cents"] = d["net_cents"] + d["vat_cents"]
        d["due_cents"] = d["total_cents"] - d["paid_cents"]
        d["status"] = "paid" if d["due_cents"] <= 0 else ("part" if d["paid_cents"] > 0 else "due")
        out.append(d)
    return out


# ------------------------------------------------------------------ parties
class PartyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str
    phone: str = Field(default="", max_length=40)


def _audit(con, request, action, entity, entity_id="", detail=None, actor="user"):
    """One row for every business write, written on the same connection as the write itself.

    Using the request's connection matters on SQLite: a second connection would hit the lock the
    write is holding and the row would be silently lost.
    """
    import json as _json

    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else ""))
    rid = getattr(request.state, "request_id", "") or ""
    try:
        if db.using_postgres():
            con.execute(
                "CREATE TABLE IF NOT EXISTS audit_log (id BIGSERIAL PRIMARY KEY,"
                " ts TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT now(), actor TEXT, entity TEXT NOT NULL,"
                " action TEXT NOT NULL, entity_id TEXT, request_id TEXT, ip TEXT, detail TEXT)"
            )
        else:
            con.execute(
                "CREATE TABLE IF NOT EXISTS audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                " ts TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP, actor TEXT, entity TEXT NOT NULL,"
                " action TEXT NOT NULL, entity_id TEXT, request_id TEXT, ip TEXT, detail TEXT)"
            )
        con.execute(
            "INSERT INTO audit_log (actor, entity, action, entity_id, request_id, ip, detail)"
            " VALUES (?,?,?,?,?,?,?)",
            (str(actor)[:120], entity[:60], action[:60], str(entity_id or "")[:120], rid[:128],
             (ip or "")[:64], _json.dumps(detail, ensure_ascii=False)[:4000] if detail else None),
        )
    except Exception:  # noqa: BLE001 - an audit failure must not fail the write
        pass


@app.get("/api/parties")
def list_parties(user=Depends(current_user), con=Depends(get_con)):
    rows = con.execute("SELECT id,name,kind,phone FROM parties WHERE user_id = ? ORDER BY id", (user["id"],)).fetchall()
    inv = _invoice_rows(con, user["id"])
    out = []
    for r in rows:
        d = dict(r)
        d["balance_cents"] = sum(i["due_cents"] for i in inv if i["party_id"] == r["id"])
        out.append(d)
    return out


@app.post("/api/parties", status_code=201)
def create_party(body: PartyIn, user=Depends(writable_user), con=Depends(get_con)):
    if body.kind not in ("customer", "supplier"):
        raise HTTPException(422, "النوع يجب أن يكون customer أو supplier")
    cur = con.execute("INSERT INTO parties(user_id,name,kind,phone) VALUES(?,?,?,?)",
                      (user["id"], body.name.strip(), body.kind, body.phone.strip()))
    return {"id": cur.lastrowid, "name": body.name.strip(), "kind": body.kind, "phone": body.phone.strip()}


@app.delete("/api/parties/{party_id}")
def delete_party(party_id: int, user=Depends(writable_user), con=Depends(get_con)):
    if not con.execute("SELECT 1 FROM parties WHERE id=? AND user_id=?", (party_id, user["id"])).fetchone():
        raise HTTPException(404, "الطرف غير موجود")
    if con.execute("SELECT 1 FROM invoices WHERE party_id=? AND user_id=?", (party_id, user["id"])).fetchone():
        raise HTTPException(409, "لا يمكن حذف طرف له فواتير")
    con.execute("DELETE FROM parties WHERE id=? AND user_id=?", (party_id, user["id"]))
    return {"ok": True}


# ------------------------------------------------------------------ invoices
class InvoiceIn(BaseModel):
    type: str
    party_id: int
    date: str
    description: str = Field(default="", max_length=200)
    net_amount: float = Field(gt=0, lt=1e9, description="amount before VAT, in pounds")
    paid_amount: float = Field(default=0, ge=0, lt=1e9, description="paid at creation, in pounds (incl. VAT)")


def _next_number(con, user_id, type_):
    prefix, start = ("INV-", 1001) if type_ == "sale" else ("PUR-", 501)
    rows = con.execute("SELECT number FROM invoices WHERE user_id = ? AND type = ?", (user_id, type_)).fetchall()
    nums = [int(r["number"][4:]) for r in rows if r["number"][4:].isdigit()]
    return prefix + str(max(nums) + 1 if nums else start)


def create_invoice_row(con, user_id, type_, party_id, date, description, net, paid):
    party = con.execute("SELECT id, kind FROM parties WHERE id = ? AND user_id = ?", (party_id, user_id)).fetchone()
    if not party:
        raise HTTPException(404, "الطرف غير موجود")
    if (type_ == "sale") != (party["kind"] == "customer"):
        raise HTTPException(422, "فاتورة البيع للعملاء وفاتورة الشراء للموردين")
    vat = acc.vat_of(net)
    if paid > net + vat:
        raise HTTPException(422, "المدفوع أكبر من إجمالي الفاتورة")
    number = _next_number(con, user_id, type_)
    con.execute("BEGIN")
    try:
        cur = con.execute(
            "INSERT INTO invoices(user_id,number,type,party_id,date,description,net_cents,vat_cents) VALUES(?,?,?,?,?,?,?,?)",
            (user_id, number, type_, party_id, date, description, net, vat))
        inv_id = cur.lastrowid
        acc.post_invoice(con, user_id, inv_id, type_, date, number, net, vat)
        if paid > 0:
            pid = con.execute("INSERT INTO payments(user_id,invoice_id,date,amount_cents) VALUES(?,?,?,?)",
                              (user_id, inv_id, date, paid)).lastrowid
            acc.post_payment(con, user_id, pid, type_, date, number, paid)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return inv_id


@app.get("/api/invoices")
def list_invoices(user=Depends(current_user), con=Depends(get_con)):
    return _invoice_rows(con, user["id"])


@app.post("/api/invoices", status_code=201)
def create_invoice(body: InvoiceIn, request: Request, user=Depends(writable_user), con=Depends(get_con)):
    if body.type not in ("sale", "purchase"):
        raise HTTPException(422, "نوع الفاتورة غير صالح")
    net = _money(body.net_amount, "مبلغ الفاتورة")
    paid = acc.to_cents(body.paid_amount) if body.paid_amount else 0
    if paid < 0:
        raise HTTPException(422, "المدفوع لا يمكن أن يكون سالباً")
    inv_id = create_invoice_row(con, user["id"], body.type, body.party_id, _check_date(body.date),
                                body.description.strip(), net, paid)
    _audit(con, request, "create", "invoice", inv_id, {"type": body.type, "net_cents": net}, actor=user["email"])
    return _invoice_rows(con, user["id"], inv_id)[0]


@app.delete("/api/invoices/{inv_id}")
def delete_invoice(inv_id: int, user=Depends(writable_user), con=Depends(get_con)):
    if not con.execute("SELECT 1 FROM invoices WHERE id=? AND user_id=?", (inv_id, user["id"])).fetchone():
        raise HTTPException(404, "الفاتورة غير موجودة")
    con.execute("BEGIN")
    pay_ids = [r["id"] for r in con.execute("SELECT id FROM payments WHERE invoice_id=? AND user_id=?", (inv_id, user["id"]))]
    for pid in pay_ids:
        con.execute("DELETE FROM journal_entries WHERE user_id=? AND ref_type='payment' AND ref_id=?", (user["id"], pid))
    con.execute("DELETE FROM journal_entries WHERE user_id=? AND ref_type='invoice' AND ref_id=?", (user["id"], inv_id))
    con.execute("DELETE FROM payments WHERE invoice_id=? AND user_id=?", (inv_id, user["id"]))
    con.execute("DELETE FROM invoices WHERE id=? AND user_id=?", (inv_id, user["id"]))
    con.execute("COMMIT")
    return {"ok": True}


class PaymentIn(BaseModel):
    date: str
    amount: float = Field(gt=0, lt=1e9)


@app.post("/api/invoices/{inv_id}/payments", status_code=201)
def record_payment(inv_id: int, body: PaymentIn, request: Request, user=Depends(writable_user), con=Depends(get_con)):
    rows = _invoice_rows(con, user["id"], inv_id)
    if not rows:
        raise HTTPException(404, "الفاتورة غير موجودة")
    inv = rows[0]
    amount = _money(body.amount, "مبلغ الدفعة")
    if amount > inv["due_cents"]:
        raise HTTPException(422, "الدفعة أكبر من المتبقي على الفاتورة")
    date = _check_date(body.date)
    con.execute("BEGIN")
    try:
        pid = con.execute("INSERT INTO payments(user_id,invoice_id,date,amount_cents) VALUES(?,?,?,?)",
                          (user["id"], inv_id, date, amount)).lastrowid
        acc.post_payment(con, user["id"], pid, inv["type"], date, inv["number"], amount)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    _audit(con, request, "create", "payment", pid, {"invoice_id": inv_id, "amount_cents": amount}, actor=user["email"])
    return _invoice_rows(con, user["id"], inv_id)[0]


# ------------------------------------------------------------------ expenses
class ExpenseIn(BaseModel):
    date: str
    category: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)
    amount: float = Field(gt=0, lt=1e9)


@app.get("/api/expenses")
def list_expenses(user=Depends(current_user), con=Depends(get_con)):
    return [dict(r) for r in con.execute(
        "SELECT id,date,category,description,amount_cents FROM expenses WHERE user_id=? ORDER BY date DESC,id DESC",
        (user["id"],))]


def create_expense_row(con, user_id, date, category, description, amount):
    con.execute("BEGIN")
    try:
        eid = con.execute("INSERT INTO expenses(user_id,date,category,description,amount_cents) VALUES(?,?,?,?,?)",
                          (user_id, date, category, description, amount)).lastrowid
        acc.post_expense(con, user_id, eid, date, category, amount)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return eid


@app.post("/api/expenses", status_code=201)
def create_expense(body: ExpenseIn, request: Request, user=Depends(writable_user), con=Depends(get_con)):
    eid = create_expense_row(con, user["id"], _check_date(body.date), body.category.strip(),
                             body.description.strip(), _money(body.amount))
    _audit(con, request, "create", "expense", eid, {"amount_cents": _money(body.amount)}, actor=user["email"])
    return {"id": eid}


@app.delete("/api/expenses/{exp_id}")
def delete_expense(exp_id: int, user=Depends(writable_user), con=Depends(get_con)):
    if not con.execute("SELECT 1 FROM expenses WHERE id=? AND user_id=?", (exp_id, user["id"])).fetchone():
        raise HTTPException(404, "المصروف غير موجود")
    con.execute("BEGIN")
    con.execute("DELETE FROM journal_entries WHERE user_id=? AND ref_type='expense' AND ref_id=?", (user["id"], exp_id))
    con.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (exp_id, user["id"]))
    con.execute("COMMIT")
    return {"ok": True}


# ------------------------------------------------------------------ reports
@app.get("/api/journal")
def journal(user=Depends(current_user), con=Depends(get_con)):
    entries = con.execute("SELECT id,date,memo,ref_type,ref_id FROM journal_entries WHERE user_id=? ORDER BY date DESC,id DESC",
                          (user["id"],)).fetchall()
    out = []
    for e in entries:
        d = dict(e)
        d["lines"] = [dict(l) for l in con.execute(
            "SELECT account_code,debit_cents,credit_cents FROM journal_lines WHERE entry_id=? ORDER BY id", (e["id"],))]
        out.append(d)
    return out


@app.get("/api/trial-balance")
def trial_balance(user=Depends(current_user), con=Depends(get_con)):
    return acc.trial_balance(con, user["id"])


@app.get("/api/summary")
def summary(user=Depends(current_user), con=Depends(get_con)):
    uid = user["id"]
    figs = acc.profit_figures(con, uid)
    monthly = con.execute(
        """SELECT substr(e.date,1,7) AS month,
                  SUM(CASE WHEN l.account_code='4010' THEN l.credit_cents-l.debit_cents ELSE 0 END) AS revenue_cents,
                  SUM(CASE WHEN l.account_code IN('5010','5020') THEN l.debit_cents-l.credit_cents ELSE 0 END) AS expense_cents
           FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id WHERE e.user_id=?
           GROUP BY month ORDER BY month DESC LIMIT 6""", (uid,)).fetchall()
    breakdown = [dict(r) for r in con.execute(
        "SELECT category, SUM(amount_cents) AS amount_cents FROM expenses WHERE user_id=? GROUP BY category ORDER BY 2 DESC", (uid,))]
    if figs["purchases_cents"]:
        breakdown.append({"category": "مشتريات وبضاعة", "amount_cents": figs["purchases_cents"]})
        breakdown.sort(key=lambda r: -r["amount_cents"])
    dues = [i for i in _invoice_rows(con, uid) if i["due_cents"] > 0]
    dues.sort(key=lambda i: i["date"])
    return {"figures": figs, "monthly": [dict(r) for r in reversed(monthly)], "expense_breakdown": breakdown, "dues": dues}


# ------------------------------------------------------------------ starter data
# The starter records read English, like the rest of the demo: a visitor who opens the guest
# account in English sees no Arabic anywhere. The page translates these names back to Arabic
# when the Arabic switch is on.
STARTER_PARTIES = [("Al Amal Trading", "customer"), ("Al Noor Distribution", "customer"),
                  ("United Supplies", "supplier"), ("Modern Materials Co.", "supplier")]


def seed_starter(con, uid: int) -> None:
    """The starter records for one account: used by the optional route and by a visitor's books."""
    ids = []
    for name, kind in STARTER_PARTIES:
        ids.append(con.execute("INSERT INTO parties(user_id,name,kind,phone) VALUES(?,?,?,'')", (uid, name + " (starter)", kind)).lastrowid)
    c = acc.to_cents
    create_invoice_row(con, uid, "sale", ids[0], "2026-11-02", "Kitchen equipment, bulk order (starter)", c(120000), c(136800))
    create_invoice_row(con, uid, "sale", ids[1], "2026-11-06", "Housewares (starter)", c(64500), c(73530))
    create_invoice_row(con, uid, "purchase", ids[2], "2026-11-04", "Goods, November batch (starter)", c(62000), c(70680))
    create_invoice_row(con, uid, "purchase", ids[3], "2026-11-13", "Packaging materials (starter)", c(24400), c(27816))
    create_expense_row(con, uid, "2026-11-01", "إيجار", "Warehouse and office rent (starter)", c(15000))
    create_expense_row(con, uid, "2026-11-05", "رواتب وأجور", "Salaries (starter)", c(38000))


@app.post("/api/starter-data", status_code=201)
def load_starter(user=Depends(writable_user), con=Depends(get_con)):
    """Optional: fills an EMPTY account with a few clearly-labelled starter records ."""
    uid = user["id"]
    if con.execute("SELECT 1 FROM parties WHERE user_id=? LIMIT 1", (uid,)).fetchone():
        raise HTTPException(409, "الحساب فيه بيانات بالفعل، بيانات البداية تُحمَّل في حساب فارغ فقط")
    seed_starter(con, uid)
    return {"ok": True}


# ------------------------------------------------------------------ OpenAPI examples
_INV = {"id": 1, "number": "INV-1001", "type": "sale", "party_id": 1, "party_name": "Customer One",
        "date": "2026-11-02", "description": "", "net_cents": 1000000, "vat_cents": 140000,
        "paid_cents": 0, "total_cents": 1140000, "due_cents": 1140000, "status": "due"}
_ERR = {"error": "validation_error", "message": "بيانات غير صالحة",
        "details": [{"field": "net_amount", "message": "Input should be greater than 0"}]}
EXAMPLES = {
    ("post", "/api/register"): {"email": "user@example.com", "name": "User"},
    ("post", "/api/login"): {"email": "user@example.com", "name": "User"},
    ("post", "/api/logout"): {"ok": True},
    ("get", "/api/me"): {"id": 1, "email": "user@example.com", "name": "User"},
    ("get", "/api/parties"): [{"id": 1, "name": "Customer One", "kind": "customer", "phone": "", "balance_cents": 1140000}],
    ("post", "/api/parties"): {"id": 1, "name": "Customer One", "kind": "customer", "phone": ""},
    ("get", "/api/invoices"): [_INV],
    ("post", "/api/invoices"): _INV,
    ("delete", "/api/invoices/{inv_id}"): {"ok": True},
    ("post", "/api/invoices/{inv_id}/payments"): {**_INV, "paid_cents": 400000, "due_cents": 740000, "status": "part"},
    ("get", "/api/expenses"): [{"id": 1, "date": "2026-11-04", "category": "إيجار", "description": "", "amount_cents": 100000}],
    ("post", "/api/expenses"): {"id": 1},
    ("delete", "/api/expenses/{exp_id}"): {"ok": True},
    ("get", "/api/journal"): [{"id": 1, "date": "2026-11-02", "memo": "فاتورة INV-1001", "ref_type": "invoice", "ref_id": 1,
                               "lines": [{"account_code": "1020", "debit_cents": 1140000, "credit_cents": 0},
                                         {"account_code": "4010", "debit_cents": 0, "credit_cents": 1000000},
                                         {"account_code": "2020", "debit_cents": 0, "credit_cents": 140000}]}],
    ("get", "/api/trial-balance"): {"accounts": [{"code": "1020", "name": "العملاء — ذمم مدينة", "type": "أصول",
                                                  "debit_cents": 1140000, "credit_cents": 0}],
                                    "total_debit_cents": 1140000, "total_credit_cents": 1140000, "balanced": True},
    ("get", "/api/summary"): {"figures": {"revenue_cents": 1000000, "net_profit_cents": 1000000, "cash_cents": 0,
                                          "vat_due_cents": 140000}, "monthly": [{"month": "2026-11", "revenue_cents": 1000000, "expense_cents": 0}],
                              "expense_breakdown": [], "dues": [_INV]},
    ("post", "/api/starter-data"): {"ok": True},
}


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
    for path, ops in schema["paths"].items():
        for method, op in ops.items():
            ex = EXAMPLES.get((method, path))
            for code, resp in op.get("responses", {}).items():
                if code in ("200", "201") and ex is not None:
                    resp.setdefault("content", {}).setdefault("application/json", {})["example"] = ex
                if code == "422":
                    resp.setdefault("content", {}).setdefault("application/json", {})["example"] = _ERR
            if path.startswith("/api/") and path not in ("/api/register", "/api/login"):
                op["responses"].setdefault("401", {"description": "Not logged in", "content": {"application/json": {
                    "example": {"error": "http_401", "message": "يجب تسجيل الدخول"}}}})
            if method in ("post", "delete"):
                op["responses"].setdefault("429", {"description": "Rate limit on write endpoints", "content": {"application/json": {
                    "example": {"error": "rate_limited", "message": "طلبات كثيرة، حاول بعد دقيقة"}}}})
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


# ------------------------------------------------------------------ static UI
# ------------------------------------------------------------------ a visitor's own books
@app.get("/demo", include_in_schema=False)
def visitor_start(request: Request, response: Response, con=Depends(get_con)):
    """One click from the portfolio: a real account, seeded, belonging to this visitor alone."""
    try:
        visitor.sweep(con)
    except Exception:
        pass
    uid = visitor.create(con, hash_pw, seed_starter)
    con.commit()
    # The cookie has to go on the response that is returned, not the injected one.
    redirect = RedirectResponse("/", status_code=303)
    _start_session(con, redirect, uid)
    return redirect


@app.post("/demo/restart", include_in_schema=False)
def visitor_restart(user=Depends(current_user), con=Depends(get_con)):
    if not visitor.is_visitor(user.get("email")):
        raise HTTPException(403, "not a visitor account")
    visitor.clear(con, user["id"])
    seed_starter(con, user["id"])
    con.commit()
    return RedirectResponse("/", status_code=303)


@app.get("/demo/leave", include_in_schema=False)
def visitor_leave(request: Request, response: Response, con=Depends(get_con)):
    token = request.cookies.get(COOKIE)
    user = None
    try:
        user = current_user(request, con)
    except Exception:
        user = None
    if user and visitor.is_visitor(user.get("email")):
        visitor.remove(con, user["id"])
        con.commit()
    elif token:
        con.execute("DELETE FROM sessions WHERE token = ?", (token,))
        con.commit()
    response.delete_cookie(COOKIE)
    return RedirectResponse("/", status_code=303)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard():
    """The dashboard built from the star export: one self-contained file, no CDN."""
    return (Path(__file__).resolve().parent.parent / "dashboard" / "dashboard.html").read_text(encoding="utf-8")


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "index.html"))


# Python's mimetypes does not know woff2 on every version, and a font served as text/plain is a
# font the browser refuses. Register it before the static mount so the answer is font/woff2.
mimetypes.add_type("font/woff2", ".woff2")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# ------------------------------------------------------------------ production kit
def _kit_query(sql, params=()):
    """Run one statement for the kit (health, status, the error sink and the audit log)."""
    con = db.connect()
    try:
        cur = con.execute(sql, params)
        try:
            return [dict(r) for r in cur.fetchall()]
        except Exception:  # noqa: BLE001 - statements with no result set
            return []
    finally:
        con.close()


def _kit_write(sql, params=()):
    """Run one write for the kit and commit it: the app's connection is autocommit, so this is one statement."""
    con = db.connect()
    try:
        con.execute(sql, params)
    finally:
        con.close()



class _KitTx:
    def __init__(self, con):
        self.con = con

    def execute(self, sql, params=()):
        return self.con.execute(sql, params)


@contextmanager
def _kit_transaction():
    """One connection for the demo rollback case: committed at the end, rolled back on any error."""
    con = db.connect()
    try:
        try:
            con.execute("BEGIN")
        except Exception:  # noqa: BLE001
            pass
        yield _KitTx(con)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

portfolio_kit.init(app, query=_kit_query, execute=_kit_write, app_name="hisabati-pro", name_ar="حساباتي برو", guard_writes=False, perf=perf.report)
demo.install(app, query=_kit_query, audit=lambda q, **kw: portfolio_kit.audit(_kit_write, **kw), app_name="hisabati-pro", transaction=_kit_transaction)


@app.get("/api/demo/sample")
def demo_sample():
    """Read-only rows a visitor can count, from the seeded starter account only.

    Item 1 asks for a real database behind a real API. Every other data route needs a login, so this
    one answers without a token: the count and the five newest invoices of the seed account, which
    exists only to be looked at. It never writes, and it never touches another account's rows.
    """
    con = db.connect()
    try:
        try:
            row = con.execute("SELECT id FROM users WHERE email = ?", ("seed@hisabati.example",)).fetchone()
        except Exception:  # noqa: BLE001 - a database with no tables yet is not an error here
            row = None
        if not row:
            return {"total": 0, "rows": [], "source": "seeded starter account",
                    "note": "this deployment has no seeded account"}
        uid = row["id"]
        total = con.execute("SELECT COUNT(*) AS n FROM invoices WHERE user_id = ?", (uid,)).fetchone()["n"]
        rows = con.execute(
            "SELECT i.id, i.number, i.type, i.date, i.description, i.net_cents, i.vat_cents "
            "FROM invoices i WHERE i.user_id = ? ORDER BY i.id DESC LIMIT 5",
            (uid,),
        ).fetchall()
        return {"total": int(total), "rows": [dict(r) for r in rows], "source": "seeded starter account"}
    finally:
        con.close()


@app.get("/api/sample")
def sample_alias():
    """The same answer as /api/demo/sample, at the shorter path a reader guesses first.

    One implementation behind two paths: the guided demo calls the long one, and someone reading the
    docs and typing /api/sample gets the same rows instead of a 404 that reads as "there is no data".
    """
    return demo_sample()


@app.get("/api/demo/guest-check")
def guest_check(con=Depends(get_con)):
    """Runs the read-only guard against the published demo account and reports what a write gets.

    The status page shows this answer, so the claim that the published login cannot change the books
    is the guard's own output at the moment the page loaded, not a sentence written by hand. It reads
    the account, runs the same dependency every write route runs, and reports the refusal.
    """
    email = sorted(GUEST_EMAILS)[0] if GUEST_EMAILS else ""
    row = con.execute("SELECT id, email, name FROM users WHERE email = ?", (email,)).fetchone()
    checked = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not row:
        return {"demo_account": None, "checkedAt": checked,
                "note": "no demo account exists on this deployment"}
    try:
        writable_user(dict(row))
    except ReadOnlyDemo:
        return {"demo_account": email, "readOnly": True, "writeStatus": 403, "error": "read_only_demo",
                "header": "X-Demo-Read-Only: 1", "checkedAt": checked,
                "note": "the same guard the write routes use, run against the demo account"}
    return {"demo_account": email, "readOnly": False, "checkedAt": checked,
            "note": "this account can write: the guard did not refuse it"}


@app.get("/api/health")
def health():
    """Liveness and readiness: 200 when the database answers, 503 when it does not."""
    import time as _time

    started = _time.perf_counter()
    try:
        _kit_query("SELECT 1")
        check = {"ok": True, "ms": round((_time.perf_counter() - started) * 1000, 1)}
        status_code = 200
    except Exception as exc:  # noqa: BLE001
        check = {"ok": False, "error": str(exc)[:200], "ms": round((_time.perf_counter() - started) * 1000, 1)}
        status_code = 503
    body = {
        "ok": check["ok"],
        "status": "ok" if check["ok"] else "degraded",
        "app": "hisabati-pro",
        "version": os.environ.get("APP_VERSION", "1.1.0"),
        "commit": os.environ.get("VERCEL_GIT_COMMIT_SHA") or os.environ.get("GIT_COMMIT") or "dev",
        "checks": {"db": check},
        "database_engine": "postgres" if _using_postgres() else "sqlite",
        "database_host": _database_host(),
    }
    return JSONResponse(body, status_code=status_code)


def _using_postgres():
    from . import db as _db

    return _db.using_postgres()


def _database_host():
    """The host the app actually reads, so a SQLite fallback cannot pass as Postgres."""
    import os as _os
    from urllib.parse import urlparse

    url = _os.environ.get("DATABASE_URL", "")
    if url:
        return urlparse(url).hostname or ""
    from . import db as _db

    return _os.path.basename(_db.DB_PATH or "")


app.add_middleware(GZipMiddleware, minimum_size=600)
# times every /api request in this process, so /api/status can publish a p95 the app measured
app.add_middleware(perf.TimingMiddleware)
