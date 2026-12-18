# Balance Confirmation

Letters asking customers (or suppliers) to confirm the year's sales, purchases
and account balance for the annual audit, and a place to keep the signed reply.

Docs: [User manual](docs/USER_MANUAL.md) · [Developer notes](docs/DEVELOPER.md)

- **Balance Confirmation Letter** (DocType): one per party, company and fiscal
  year. Draft figures follow the books on every save; submitting marks the
  letter Sent and freezes them. **Upload Signed Copy** attaches the party's
  signed letter and records it as Confirmed or Disputed (on a draft it also
  submits the letter).
- **Balance Confirmation Status** (Report): customers and suppliers whose sales
  or purchases for the year are above the threshold, or that have a letter, one
  row per party (a customer that is also a supplier is one row), with where its
  confirmation stands (No Letter, Draft, Sent, No Reply, Confirmed, Disputed).
  Filter on Party Type and on Signed Copy Received / Not Received; **Show All
  Parties** adds everyone below the limit (with opening and closing balances as per
  books); **Create Missing Letters** drafts the rest. The limit is **Balance
  Confirmation Limit** in Nepal Compliance Settings (1,00,000 by default).
- **Balance Confirmation Letter** (Print Format): the letter, with the chosen
  letter head as header and footer.
- Customer / Supplier form: **Create → Balance Confirmation** prints the
  letter for the chosen fiscal year (last year by default, the one being
  audited), creating the draft if needed.
- List view: **Create Letters** drafts letters for every customer (by sales) and
  supplier (by purchases), VAT included, above the limit from Nepal Compliance
  Settings in the fiscal year (last year by default), or, with a Party Type and
  **Parties** chosen, for just those parties whatever their turnover.

A customer that is also a supplier (Party Link, or one supplier with the same
PAN) gets one letter with both sides and one netted balance.

## Where it lives

Part of `nepal_compliance`: the DocType, reports and print format are in the
**Nepal Compliance** module, and the shared code (`figures.py`, `party.js`,
`setup.py`) is in this folder. **Accounting sidebar → Balance Confirmation** has
links to the letters, the status report and Party Ledger (FY); `setup.py` adds them
to the site's sidebar layer after every migrate. See the
[developer notes](docs/DEVELOPER.md) for deploying without a migrate.
