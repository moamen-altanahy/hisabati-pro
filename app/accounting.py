"""Money maths and journal posting. All amounts are integer piastres (cents)."""
VAT_RATE_PERCENT = 14

# code -> (Arabic name, type)
CHART = {
    "1010": ("النقدية (المحصّل فعلياً)", "أصول"),
    "1020": ("العملاء — ذمم مدينة", "أصول"),
    "1030": ("ضريبة مدخلات قابلة للخصم", "أصول"),
    "2010": ("الموردون — ذمم دائنة", "خصوم"),
    "2020": ("ضريبة قيمة مضافة مستحقة (مخرجات)", "خصوم"),
    "4010": ("إيرادات المبيعات", "إيرادات"),
    "5010": ("المشتريات", "مصروفات"),
    "5020": ("مصروفات التشغيل", "مصروفات"),
}


def to_cents(value) -> int:
    """Convert a pounds amount (str/float/int) to integer piastres, rounding half up."""
    from decimal import Decimal, ROUND_HALF_UP
    d = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(d * 100)


def vat_of(net_cents: int) -> int:
    """14% VAT on a net amount, rounded half up to the piastre."""
    return (net_cents * VAT_RATE_PERCENT + 50) // 100


def post(con, user_id, date, memo, ref_type, ref_id, lines):
    """lines = [(account_code, debit_cents, credit_cents)]; must balance."""
    debit = sum(l[1] for l in lines)
    credit = sum(l[2] for l in lines)
    if debit != credit:
        raise ValueError("unbalanced journal entry")
    cur = con.execute(
        "INSERT INTO journal_entries(user_id,date,memo,ref_type,ref_id) VALUES(?,?,?,?,?)",
        (user_id, date, memo, ref_type, ref_id))
    eid = cur.lastrowid
    for code, d, c in lines:
        if d or c:
            con.execute(
                "INSERT INTO journal_lines(entry_id,account_code,debit_cents,credit_cents) VALUES(?,?,?,?)",
                (eid, code, d, c))
    return eid


def post_invoice(con, user_id, inv_id, type_, date, number, net, vat):
    total = net + vat
    if type_ == "sale":
        lines = [("1020", total, 0), ("4010", 0, net), ("2020", 0, vat)]
    else:
        lines = [("5010", net, 0), ("1030", vat, 0), ("2010", 0, total)]
    return post(con, user_id, date, "فاتورة " + number, "invoice", inv_id, lines)


def post_payment(con, user_id, pay_id, type_, date, number, amount):
    if type_ == "sale":
        lines = [("1010", amount, 0), ("1020", 0, amount)]
    else:
        lines = [("2010", amount, 0), ("1010", 0, amount)]
    return post(con, user_id, date, "دفعة على فاتورة " + number, "payment", pay_id, lines)


def post_expense(con, user_id, exp_id, date, category, amount):
    return post(con, user_id, date, "مصروف: " + category, "expense", exp_id,
                [("5020", amount, 0), ("1010", 0, amount)])


def trial_balance(con, user_id):
    rows = con.execute(
        """SELECT l.account_code AS code, SUM(l.debit_cents) AS d, SUM(l.credit_cents) AS c
           FROM journal_lines l JOIN journal_entries e ON e.id = l.entry_id
           WHERE e.user_id = ? GROUP BY l.account_code ORDER BY l.account_code""",
        (user_id,)).fetchall()
    by = {r["code"]: (r["d"], r["c"]) for r in rows}
    out, td, tc = [], 0, 0
    for code in sorted(CHART):
        d, c = by.get(code, (0, 0))
        net = d - c
        out.append({"code": code, "name": CHART[code][0], "type": CHART[code][1],
                    "debit_cents": net if net > 0 else 0,
                    "credit_cents": -net if net < 0 else 0})
        td += net if net > 0 else 0
        tc += -net if net < 0 else 0
    return {"accounts": out, "total_debit_cents": td, "total_credit_cents": tc, "balanced": td == tc}


def balances(tb):
    return {a["code"]: a["debit_cents"] - a["credit_cents"] for a in tb["accounts"]}


def profit_figures(con, user_id):
    tb = trial_balance(con, user_id)
    b = balances(tb)
    revenue = -b["4010"]
    purchases = b["5010"]
    opex = b["5020"]
    gross = revenue - purchases
    return {"revenue_cents": revenue, "purchases_cents": purchases, "gross_profit_cents": gross,
            "opex_cents": opex, "net_profit_cents": gross - opex,
            "cash_cents": b["1010"], "receivable_cents": b["1020"], "payable_cents": -b["2010"],
            "vat_output_cents": -b["2020"], "vat_input_cents": b["1030"],
            "vat_due_cents": -b["2020"] - b["1030"]}
