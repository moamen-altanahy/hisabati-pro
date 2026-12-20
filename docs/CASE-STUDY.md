# Case study: Hisabati Pro, Arabic accounting with a real ledger

**Live.** https://hisabati-pro.vercel.app · **Status.** https://hisabati-pro.vercel.app/status ·
**API docs.** https://hisabati-pro.vercel.app/docs · **Code.** https://github.com/moamen-altanahy/hisabati-pro

Numbers below are from `status.json` (CI run 50384598504, 18 December 2026) and from the two benchmark
files in `docs/`; the live status page shows the latest run.

## The problem

A small shop owner keeps invoices in a spreadsheet. VAT is calculated by hand, "who still owes me money"
needs a manual filter, and profit is a guess because VAT gets mixed into revenue. The four questions that
matter — who owes me, what do I owe, how much VAT is due, what is my real profit — all need the same
source of truth, and a spreadsheet is not one.

## What was built

An Arabic accounting app with real accounts: customers and suppliers, sales and purchase invoices with
14% VAT, full and partial payments, expenses, a double-entry journal, a trial balance and the profit
figures that follow from it. Every invoice, payment and expense posts a balanced entry; a payment larger
than the balance is refused; each user sees only their own rows. A new account starts empty, and the
starter dataset that ships with the app is labelled as such inside the app.

## How it is put together

FastAPI on Vercel, Postgres (Neon) in production and SQLite locally through one set of statements, the
original Arabic RTL interface as a client of the API, money stored as integer piastres, and a journal
that everything is derived from. Detail in `docs/ARCHITECTURE.md`; the reasoning in `docs/DECISIONS.md`.

## The hard parts, and what was done about them

**VAT that has to agree with the invoice to the piastre.** 14% on a line that is not a round number
produces a fraction of a piastre. Amounts are integers in piastres and VAT rounds half-up once, at the
point the invoice is created, so the invoice total, the journal entry and the trial balance are the same
number. The unit tests assert the rounding at the boundary.

**A list endpoint that got slower with volume.** `scripts/benchmark.py` seeds a throwaway database with
2,000 invoices and times the endpoints over HTTP. Before the index on `payments(invoice_id)` and before
replacing a per-row subquery with a join, `GET /api/invoices` measured 107.0 ms p95 and `GET /api/summary`
109.3 ms; after, 39.2 ms and 55.3 ms on the same workload. Both runs are in the repo
(`docs/benchmark-before-index.json`, `docs/benchmark-result.json`), and the write endpoint's numbers moved
between runs (4.1 ms, 5.2 ms, 17.5 ms p95), so they are not claimed as an improvement.

**A bug the benchmark found, not the tests.** The first version shared one SQLite connection across
threads, which fails under concurrent requests. The benchmark hit it; it is fixed. The README records that
it has no test of its own yet, which is the honest state.

**Keeping the interface and replacing the data.** The UI came from an earlier single-file version whose
numbers were hardcoded in the browser. It now reads and writes through the API, so the design did not have
to be redone and there is still one deploy unit.

## Numbers, measured

| Measure | Number | Where it came from |
| --- | --- | --- |
| Tests | 43 (26 unit, 17 end-to-end), 0 failed | pytest results and the e2e log, run 50384598504 |
| Coverage | 78.3% statements, branches, functions and lines | the coverage summary of the same run |
| Response time | p95 138.1 ms over 300 requests at concurrency 15, 0 errors | the load test in that run |
| Backup | dump 25,713 bytes, 10 tables compared, 10 matched | the restore drill in that run |
| Benchmark, 2,000 invoices | invoices 39.2 ms p95, summary 55.3 ms, trial balance 3.7 ms | `docs/benchmark-result.json` |
| Rate limit, live | 75 rapid writes → 60 × `201`, 15 × `429` | the live check recorded in the README |

## What is deliberately not there

No staging deployment with its own database. No email verification or password reset: registration is
open and the app says so. The rate limiter is in process memory, so each instance has its own budget.
Editing and voiding an invoice is not there yet — only delete — and the README lists it as the next thing
rather than pretending the flow is complete.

---

# دراسة حالة: حساباتي برو — محاسبة عربية بدفتر حقيقي

**النسخة الشغالة.** https://hisabati-pro.vercel.app · **صفحة الحالة.** https://hisabati-pro.vercel.app/status ·
**توثيق الـAPI.** https://hisabati-pro.vercel.app/docs · **الكود.** https://github.com/moamen-altanahy/hisabati-pro

الأرقام تحت من `status.json` (تشغيل 50384598504، 18 ديسمبر 2026) ومن ملفي القياس في `docs/`؛ وصفحة الحالة
الشغالة بتعرض آخر تشغيل.

## المشكلة

صاحب محل صغير بيحتفظ بالفواتير في شيت إكسيل. الضريبة بتتحسب بالإيد، و"مين لسه مديون لي" محتاج فلتر يدوي،
والربح تخمين لأن الضريبة بتتخلط مع الإيراد. الأربع أسئلة المهمة — ليا كام، وعليا كام، والضريبة المستحقة كام،
وربحي الحقيقي كام — كلهم محتاجين نفس المصدر الواحد، والشيت مش مصدر.

## إيه اللي اتبنى

تطبيق محاسبة عربي بحسابات حقيقية: عملاء وموردين، فواتير بيع وشراء بضريبة 14%، دفعات كاملة وجزئية، مصروفات،
دفتر يومية مزدوج، ميزان مراجعة، وأرقام الربح اللي بتطلع منه. كل فاتورة ودفعة ومصروف بترحّل قيد متوازن؛
والدفعة الأكبر من الرصيد بتترفض؛ وكل مستخدم بيشوف سطوره بس. الحساب الجديد بيبدأ فاضي، وبيانات البداية اللي
مع التطبيق معلّمة جوه التطبيق إنها بداية.

## إزاي مبني

FastAPI على Vercel، وPostgres (Neon) في الإنتاج وSQLite محليًا من نفس الجمل، والواجهة العربية الأصلية بقت
عميل للـAPI، والفلوس متخزنة بالقروش كأعداد صحيحة، والدفتر هو اللي كل حاجة بتتفرّع منه. التفاصيل في
`docs/ARCHITECTURE.md` والقرارات في `docs/DECISIONS.md`.

## أصعب الحاجات، وإيه اللي اتعمل فيها

**ضريبة لازم توافق الفاتورة بالقرش.** 14% على سطر مش رقم صحيح بتطلع كسر قرش. المبالغ أعداد صحيحة بالقروش
والضريبة بتقرّب مرة واحدة half-up وقت إنشاء الفاتورة، فإجمالي الفاتورة والقيد وميزان المراجعة نفس الرقم.
اختبارات الوحدة بتأكد التقريب عند الحد.

**قائمة بتبطأ مع الحجم.** `scripts/benchmark.py` بيزرع قاعدة مؤقتة بـ2,000 فاتورة وبيقيس الـendpoints على
HTTP. قبل الفهرس على `payments(invoice_id)` وقبل استبدال subquery لكل سطر بـjoin، كان `GET /api/invoices`
بـ107.0 مللي p95 و`GET /api/summary` بـ109.3؛ وبعدهم 39.2 و55.3 على نفس الحمل. التشغيلين محفوظين في الريبو
(`docs/benchmark-before-index.json` و`docs/benchmark-result.json`)، وأرقام الكتابة اتحركت بين التشغيلات
(4.1 و5.2 و17.5 مللي p95) فمش بنقول إنها تحسّنت.

**بق لقاه القياس مش الاختبارات.** أول نسخة كانت بتشارك اتصال SQLite واحد بين threads، وده بيفشل مع الطلبات
المتوازية. القياس هو اللي وقّع عليه؛ واتصلح. والـREADME بيسجل إنه لسه مالوش اختبار خاص، وده الوضع بأمانة.

**نحتفظ بالواجهة ونستبدل البيانات.** الواجهة جاية من نسخة قديمة بملف واحد وأرقامها كانت مكتوبة في المتصفح.
بقت بتقرأ وتكتب من الـAPI، فالتصميم مأخدش شغل زيادة وفضل deploy واحد.

## الأرقام، مقاسة

| المقياس | الرقم | مصدره |
| --- | --- | --- |
| الاختبارات | 43 (26 unit و17 end-to-end)، صفر فاشل | نتائج pytest وسجل الـe2e، تشغيل 50384598504 |
| التغطية | 78.3% في statements وbranches وfunctions وlines | ملخص التغطية لنفس التشغيل |
| زمن الاستجابة | p95 = 138.1 مللي ثانية على 300 طلب بتزامن 15، صفر أخطاء | اختبار الضغط في نفس التشغيل |
| النسخ الاحتياطي | dump بحجم 25,713 بايت، 10 جداول اتقارنت و10 اتطابقوا | اختبار الاستعادة في نفس التشغيل |
| القياس على 2,000 فاتورة | الفواتير 39.2 مللي p95، الملخص 55.3، ميزان المراجعة 3.7 | `docs/benchmark-result.json` |
| حد الطلبات، لايف | 75 كتابة سريعة → 60 × `201` و15 × `429` | الفحص المسجل في الـREADME |

## اللي مش موجود بالقصد

مفيش بيئة staging بقاعدة بيانات خاصة بيها. مفيش تحقق إيميل ولا استعادة كلمة سر: التسجيل مفتوح والتطبيق
بيقول كده. حد الطلبات في ذاكرة العملية، فكل نسخة ليها حدها. تعديل وإلغاء فاتورة لسه مش موجودين — حذف بس —
والـREADME بيحطهم في اللي جاي بدل ما يدّعي إن المسار كامل.
