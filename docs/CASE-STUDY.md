# Case study: Hisabati Pro

**Live.** <https://hisabati-pro.vercel.app> · **Status.** <https://hisabati-pro.vercel.app/status> ·
**Code.** <https://github.com/moamen-altanahy/hisabati-pro>

An Arabic accounting app for a small trading business: customers and suppliers, sales and purchase
invoices with 14% VAT, partial payments, a double-entry journal, a trial balance and profit figures,
with every number computed from PostgreSQL through an API.

The hard parts are the ones a reviewer recognises: VAT rounding that must never drift (whole piastres,
half-up), a payment that must never exceed the balance, and a journal that must balance for every
event that moves money. Each is covered by a test.

## Results, measured

| Measure | Where it comes from |
| --- | --- |
| tests | `/status` — the pytest run |
| coverage | `/status` — the coverage report |
| p95 response time | `/status` — the load test |
| backup restore | the restore drill in CI, table by table |
