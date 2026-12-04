import json
b=json.load(open('../benchmark-run2.json'))
r={x['endpoint']:x for x in b['results']}
def row(k,label): return f"<tr><td dir=ltr>{label}</td><td dir=ltr>{r[k]['p50_ms']} ms</td><td dir=ltr>{r[k]['p95_ms']} ms</td></tr>"
CSS="""
@page{size:A4;margin:14mm}
body{font-family:'Noto Naskh Arabic','Noto Sans Arabic','DejaVu Sans',sans-serif;color:#17332b;font-size:10.5px;line-height:1.4}
h1{font-size:24px;margin:0 0 2px;color:#0b6b4f} h2{font-size:14px;margin:14px 0 4px;color:#0b6b4f;border-bottom:2px solid #cfe8dd;padding-bottom:2px}
.sub{color:#5c7a6f;margin-bottom:8px} table{border-collapse:collapse;width:100%;margin:4px 0} td,th{border:1px solid #cfe8dd;padding:4px 8px;text-align:start} th{background:#e8f5ee}
.kpi{display:flex;gap:8px;margin:8px 0}.kpi div{flex:1;background:#f1f9f5;border:1px solid #cfe8dd;border-radius:8px;padding:6px 8px}.kpi b{display:block;font-size:17px;color:#0b6b4f}
img{width:100%;height:110px;object-fit:cover;object-position:top;border:1px solid #cfe8dd;border-radius:6px} ul{margin:2px 0;padding-inline-start:18px}
"""
def page(lang):
    ar=lang=='ar'
    T=dict(
    title="حساباتي برو" if ar else "Hisabati Pro",
    sub="دراسة حالة: نظام محاسبة صغير بقاعدة بيانات وAPI حقيقية" if ar else "Case study: a small accounting app with a real database and API",
    h_prob="المشكلة" if ar else "Problem",
    prob="محل صغير يحتاج فواتير بضريبة قيمة مضافة 14%، تحصيل دفعات، ومعرفة الربح والرصيد النقدي بدون أن يمسك دفتر قيود يدويًا. النسخة الأصلية كانت صفحة HTML تحفظ الأرقام في المتصفح فقط." if ar else "A small shop needs invoices with 14% VAT, payments, and its profit and cash position without keeping a manual ledger. The original was a single HTML page that kept numbers in the browser only.",
    h_built="ما تم بناؤه" if ar else "What was built",
    built=["واجهة الأصلية نفسها أُعيد ربطها بـ API: تسجيل دخول، وبيانات كل مستخدم منفصلة","FastAPI مع SQL مُعامَل (parameterized) وقاعدة PostgreSQL (SQLite محليًا)","كل فاتورة تُنشئ قيد يومية مزدوج تلقائيًا (مدين/دائن) وحساب ضريبة القيمة المضافة بالقروش كأعداد صحيحة","ميزان المراجعة والأرباح من القيود في قاعدة البيانات، لا من المتصفح","توثيق OpenAPI على /docs، رسائل خطأ JSON واضحة، وحد لعدد عمليات الكتابة","منشور على Vercel مع Neon Postgres. تجربة حية: 75 عملية كتابة سريعة أعطت 60 نجاح ثم 15 رفض (429)، والبيانات بقيت بعد إعادة النشر"] if ar else ["The original UI rewired to an API: login, with each user's data kept separate","FastAPI with parameterized SQL on PostgreSQL (SQLite locally)","Each invoice posts a balanced double-entry journal and VAT, computed in integer piastres","Trial balance and profit come from journal rows in the database, not the browser","OpenAPI docs at /docs, clean JSON errors, and a rate limit on writes","Deployed on Vercel with Neon Postgres. Live test: 75 rapid writes gave 60 successes then 15 rejections (429), and data survived a redeploy"],
    h_num="أرقام حقيقية" if ar else "Real numbers",
    k=[("17","اختبار آلي ناجح (API وVAT) على SQLite وPostgreSQL" if ar else "automated tests passing (API and VAT), on SQLite and PostgreSQL"),("2,000","فاتورة في اختبار الأداء" if ar else "invoices in the benchmark"),(f"{r['GET /api/trial-balance']['p50_ms']} ms","وسيط ميزان المراجعة" if ar else "median trial balance")],
    bench_h=("الطلب","الوسيط","p95") if ar else ("Request","Median","p95"),
    note="القياس: SQLite، معالج واحد، على نفس الجهاز، 2000 فاتورة. إضافة فهرس وربط واحد خفّضت قائمة الفواتير من 95 إلى 36 ms والملخص من 102 إلى 41 ms. على الاستضافة المجانية ستكون الأرقام مختلفة." if ar else "Measured on SQLite, one CPU, same machine, 2,000 invoices. One index and one join cut the invoice list from 95 to 36 ms and the summary from 102 to 41 ms. Numbers on free hosting will differ.",
    h_bug="مشكلة حقيقية وُجدت" if ar else "A real bug found",
    bug="الاختبار تحت الحمل كشف أن اتصال SQLite كان يُستخدم من أكثر من thread. تم إصلاحه (WAL وcheck_same_thread). لا يوجد له اختبار مخصص بعد." if ar else "The load run exposed an SQLite connection used across threads. Fixed (WAL, check_same_thread). It has no dedicated test yet.",
    h_next="الخطوة التالية" if ar else "What I would do next",
    nxt=["حد المعدل في ذاكرة التطبيق فقط؛ سيحتاج Redis عند تشغيل أكثر من نسخة","ترحيل قاعدة البيانات بأداة migrations بدل إنشاء الجداول عند التشغيل","اختبار مخصص لمشكلة الـ threads، وتقارير ضريبية شهرية"] if ar else ["The rate limit is in-process; it needs Redis for more than one instance","Use a migrations tool instead of creating tables at start-up","A dedicated test for the threading bug, and monthly VAT reports"],
    shots="لقطات من التطبيق" if ar else "Screenshots")
    ul=lambda l:"<ul>"+"".join(f"<li>{x}</li>" for x in l)+"</ul>"
    kp="".join(f"<div><b dir=ltr>{a}</b>{t}</div>" for a,t in T['k'])
    rows=row('GET /api/invoices','GET /api/invoices'+(' (2000)' if True else ''))+row('GET /api/summary','GET /api/summary')+row('GET /api/trial-balance','GET /api/trial-balance')+row('GET /api/journal','GET /api/journal')+row('POST /api/invoices','POST /api/invoices')
    return f"""<html lang="{lang}" dir="{'rtl' if ar else 'ltr'}"><head><meta charset="utf-8"><style>{CSS}{'' if ar else 'body{font-family:Helvetica,Arial,sans-serif}'}</style></head><body>
<h1>{T['title']}</h1><div class=sub>{T['sub']}</div>
<h2>{T['h_prob']}</h2><p>{T['prob']}</p>
<h2>{T['h_built']}</h2>{ul(T['built'])}
<h2>{T['h_num']}</h2><div class=kpi>{kp}</div>
<table><tr><th>{T['bench_h'][0]}</th><th>{T['bench_h'][1]}</th><th>{T['bench_h'][2]}</th></tr>{rows}</table><p style="font-size:10px;color:#5c7a6f">{T['note']}</p>
<h2>{T['h_bug']}</h2><p>{T['bug']}</p>
<h2>{T['h_next']}</h2>{ul(T['nxt'])}
<h2>{T['shots']}</h2><div style="display:flex;gap:8px"><img src="../screenshots/06-dashboard.png"><img src="../screenshots/07-trial-balance.png"></div>
</body></html>"""
for l in('ar','en'): open(f'case-study-{l}.html','w').write(page(l))
