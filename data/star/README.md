# Star export

Written by `scripts/export_star.py` out of the app's own database (`data/hisabati.db`). No row is typed by hand; an empty table is written with its header and says 0 rows.

| file | table | rows | columns |
| --- | --- | --- | --- |
| `expenses` | expenses | 16 | id, user_id, date, category, description, amount_cents |
| `invoices` | invoices | 32 | id, user_id, number, type, party_id, date, description, net_cents, vat_cents |
| `journal_entries` | journal_entries | 80 | id, user_id, date, memo, ref_type, ref_id |
| `journal_lines` | journal_lines | 192 | id, entry_id, account_code, debit_cents, credit_cents |
| `dim_parties` | parties | 32 | id, user_id, name, kind, phone |
| `payments` | payments | 32 | id, user_id, invoice_id, date, amount_cents |
| `dim_users` | users | 8 | id, email, name, pw_hash, salt, created_at |

Fact tables keep the grain of their source table: one row per record. Dimension tables are the tables marked `dim_`; join them on the id column they share with the fact table (`party_id`, `invoice_id`, `code`, ...).
