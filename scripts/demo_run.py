"""Drives the real app in a browser: records a video and takes screenshots. Uses a throwaway DB."""
import os, subprocess, sys, tempfile, time, shutil
from playwright.sync_api import sync_playwright

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get("BASE_URL")
srv = None
if not BASE:
    BASE = "http://127.0.0.1:8793"
    env = dict(os.environ, DB_PATH=os.path.join(tempfile.mkdtemp(), "demo.db"))
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8793", "--log-level", "warning"], cwd=root, env=env)
    time.sleep(2.5)
shots = os.path.join(root, "docs", "screenshots")
vid_dir = "/tmp/vid"; shutil.rmtree(vid_dir, ignore_errors=True)
CAP_JS = """(t)=>{let d=document.getElementById('__cap');if(!d){d=document.createElement('div');d.id='__cap';
d.style.cssText='position:fixed;left:0;right:0;bottom:0;z-index:99999;background:rgba(10,30,24,.92);color:#fff;font:600 24px/1.5 "Noto Sans Arabic",sans-serif;padding:14px 24px;text-align:center;direction:rtl';document.body.appendChild(d);}document.body.style.paddingBottom='90px';d.textContent=t;}"""

def shot(page, path):
    page.evaluate("()=>{const d=document.getElementById('__cap');if(d)d.style.display='none'}")
    page.screenshot(path=path)
    page.evaluate("()=>{const d=document.getElementById('__cap');if(d)d.style.display='block'}")

def cap(page, text, wait=2.2):
    page.evaluate(CAP_JS, text); page.wait_for_timeout(int(wait * 1000))

try:
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1280, "height": 800}, locale="ar-EG", record_video_dir=vid_dir, record_video_size={"width": 1280, "height": 800})
        pg = ctx.new_page(); pg.set_default_timeout(15000)
        pg.goto(BASE); pg.wait_for_selector("#auth-form")
        cap(pg, "حساباتي برو: تطبيق محاسبة بقاعدة بيانات وAPI حقيقي", 2.5)
        shot(pg, shots + "/01-login.png")
        pg.click("#auth-switch"); cap(pg, "بنعمل حساب جديد. كل مستخدم بياناته خاصة بيه", 1.5)
        pg.fill("#a-name", "مستخدم جديد"); pg.fill("#a-email", os.environ.get("DEMO_EMAIL", "demo@example.com")); pg.fill("#a-pass", os.environ.get("DEMO_PASS", "demo-password-1"))
        pg.wait_for_timeout(800); pg.click("#auth-submit")
        pg.wait_for_selector("#app:not([hidden])")
        cap(pg, "الحساب جديد وفاضي: مفيش فواتير ولا أرقام جاهزة. الصفر ده من قاعدة البيانات", 3)
        shot(pg, shots + "/02-empty-dashboard.png")
        # parties
        pg.click('.tab[data-view="parties"]'); cap(pg, "نضيف عميل ومورد", 1)
        for name, kind in [("شركة الأمل للتجارة", "customer"), ("المتحدة للتوريدات", "supplier")]:
            pg.click("#btn-add-party"); pg.fill("#pt-name", name); pg.select_option("#pt-kind", kind); pg.wait_for_timeout(500)
            pg.click("#form-party button[type=submit]"); pg.wait_for_timeout(900)
        # invoice
        pg.click('.tab[data-view="invoices"]'); cap(pg, "فاتورة بيع بمبلغ 10,000 قبل الضريبة", 1)
        pg.click("#btn-add-inv"); pg.fill("#f-amount", "10000"); pg.fill("#f-desc", "فاتورة بيع"); pg.wait_for_timeout(500)
        cap(pg, "الضريبة 14% = 1,400 والإجمالي 11,400. بتتحسب بالقرش", 3)
        shot(pg, shots + "/03-invoice-form.png")
        pg.click("#f-submit"); pg.wait_for_timeout(1200)
        cap(pg, "الفاتورة اتحفظت في قاعدة البيانات وحالتها مستحقة", 2.5)
        pg.click('.tab[data-view="dash"]'); cap(pg, "لوحة التحكم: الإيراد 10,000 والربح محسوبين من القيود، والمتبقي 11,400 على العميل", 3.5)
        pg.click('.tab[data-view="reports"]'); cap(pg, "ميزان المراجعة قبل الدفعة: مدين 11,400 = دائن 11,400", 3.5)
        # payment
        pg.click('.tab[data-view="invoices"]'); cap(pg, "نسجل دفعة 4,000 من العميل", 1)
        pg.click("#inv-body [data-pay]"); pg.fill("#p-amount", "4000"); pg.wait_for_timeout(600)
        pg.click("#form-pay button[type=submit]"); pg.wait_for_timeout(1200)
        cap(pg, "الفاتورة بقت جزئية. المتبقي 7,400", 2.5)
        shot(pg, shots + "/04-invoices-partial.png")
        # expense
        pg.click('.tab[data-view="ledger"]'); cap(pg, "ونسجل مصروف إيجار 1,000", 1)
        pg.click("#btn-add-exp"); pg.select_option("#e-cat", "إيجار"); pg.fill("#e-amount", "1000"); pg.wait_for_timeout(500)
        pg.click("#form-exp button[type=submit]"); pg.wait_for_timeout(1200)
        cap(pg, "دفتر اليومية: كل عملية ليها قيد مدين ودائن", 3)
        shot(pg, shots + "/05-journal.png")
        pg.click('.tab[data-view="dash"]'); pg.wait_for_timeout(800)
        cap(pg, "الأرصدة اتحدّثت من قاعدة البيانات: النقدية 3,000 والربح 9,000", 3.5)
        shot(pg, shots + "/06-dashboard.png")
        pg.click('.tab[data-view="reports"]'); pg.wait_for_timeout(600)
        cap(pg, "ميزان المراجعة بعد الدفعة والمصروف: لسه متوازن", 3.5)
        shot(pg, shots + "/07-trial-balance.png")
        pg.goto(BASE + "/docs"); pg.wait_for_selector(".swagger-ui", timeout=20000); pg.wait_for_timeout(1500)
        shot(pg, shots + "/08-api-docs.png")
        cap(pg, "وفيه توثيق للـ API على /docs", 2.5)
        ctx.close(); b.close()
finally:
    if srv: srv.terminate()
vids = [f for f in os.listdir(vid_dir) if f.endswith(".webm")]
shutil.copy(os.path.join(vid_dir, vids[0]), "/tmp/demo.webm"); print("ok")
