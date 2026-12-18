# Balance Confirmation: Developer Notes

This feature produces the annual audit "Confirmation of Transaction & Account
Balance" letters for customers and suppliers, stores the signed replies and shows a
status report. It is part of `nepal_compliance` (module **Nepal Compliance**) and
is reached from the Accounting sidebar. It began in `yarsa_common` as its own module
and moved here on 2026-12-18. User-facing behaviour is in
[USER_MANUAL.md](USER_MANUAL.md).

> **Most important points**
> - **Shared helpers** live in `nepal_compliance/balance_confirmation/` (`figures.py`,
>   `party.js`, `setup.py`); the DocType, reports and print format sit in the
>   Nepal Compliance module folder.
> - **One letter per party per year, counting both sides.** A customer and its
>   supplier record (Party Link or same PAN) share **one** letter. `find_letter()`
>   enforces this everywhere.
> - **Draft figures follow the books; submitting freezes them.** Reply fields are
>   `allow_on_submit`.
> - **The PDF uses the Chrome generator.** wkhtmltopdf on this bench can't print
>   the letter-head footer, and Print Settings hold a 60x40 mm label size.
> - **Accounting sidebar links** are added to the site's sidebar layer by
>   `setup.after_migrate`, never to ERPNext's files.

---

## 1. Layout

```
nepal_compliance/balance_confirmation/
├── figures.py                 # all money: turnover split, balances, linked party, threshold
├── setup.py                   # after_migrate: drop old module, add Accounting sidebar links
├── party.js                   # Customer/Supplier form: Create → Balance Confirmation
├── README.md                  # summary
└── docs/                      # USER_MANUAL.md, DEVELOPER.md, images/

nepal_compliance/nepal_compliance/          # the Nepal Compliance module
├── doctype/balance_confirmation_letter/
│   ├── balance_confirmation_letter.json   # DocType (submittable)
│   ├── balance_confirmation_letter.py     # controller + whitelisted API
│   ├── balance_confirmation_letter.js     # form: Refresh Figures, Upload Signed Copy
│   └── balance_confirmation_letter_list.js# list: status tags, bulk create, report link
├── print_format/balance_confirmation_letter/  # Jinja letter (Chrome PDF)
├── report/balance_confirmation_status/        # Script Report: who confirmed, who's pending
└── report/party_ledger_(fy)/                  # Script Report: one party's ledger for a FY
```

**Hooks** in `nepal_compliance/hooks.py`:

- `after_migrate`: `nepal_compliance.balance_confirmation.setup.after_migrate`
- `doctype_js`: `"Customer"` and `"Supplier"` → `"balance_confirmation/party.js"`

**Module**: `Nepal Compliance`. The DocType is called
**Balance Confirmation *Letter*** because `nepal_compliance` already has a *report*
named "Balance Confirmation". That old report (all-time ledger totals, no fiscal
year) was removed on 2026-12-18 by `patches/remove_balance_confirmation_report.py`;
Show All Parties replaces it.

---

## 2. Data model: `Balance Confirmation Letter`

- **Naming**: `BCL-.{fiscal_year}.-.####` (old-style expression, giving names like
  `BCL-2025-2026-0001`).
  - Don't switch to `format:` with a bare `{####}`. That shares Frappe's global ""
    series, and the first letter came out as `…-5034`.
- **Submittable.** `title_field = party_name`. The default print format is the letter.
- **Field groups**:

| Group | Fields | Notes |
|---|---|---|
| Party | `party_type` (Customer/Supplier), `party` (Dynamic Link), `party_name`, `tax_id`, `linked_party_type` (hidden), `linked_party` | `linked_party` is the same business on the other side. |
| Period | `company`, `fiscal_year`, `from_date`, `to_date`, `fiscal_year_label` | `to_date` is capped at today; the label is the BS year, e.g. `2082/83`. |
| Letter | `letter_date`, `letter_head` (allow_on_submit), `reply_within_days` (15), `currency` | |
| Figures | `opening_balance`, `closing_balance`, `{sales,purchase}_{taxable,vat,non_taxable,total}` | Read-only, company currency; balances are signed (+ = Dr). **`precision: 2`** on every Currency field, because both sites set currency precision to 4. |
| Reply | `status`, `signed_copy` (Attach), `reply_result`, `reply_date`, `party_balance`, `reply_remarks` | **All `allow_on_submit`**, `status` included, or saving after submit raises `UpdateAfterSubmitError`. |

- **Permissions**:
  - Accounts Manager: full.
  - Accounts User: everything except cancel and delete.
  - Auditor: read, print and report.

### Lifecycle

| Hook | Does |
|---|---|
| `validate` | 1. Sets party details (and auto-links the other side when new). 2. Sets the period. 3. **Blocks duplicates.** 4. Defaults the letter head. 5. Recomputes the figures (draft only). 6. Validates the reply. 7. Sets the status. |
| `before_submit` | Recomputes the figures one last time (they're frozen from here on). |
| `before_update_after_submit` | `validate_reply()` + `set_status()`. Note: **`validate` does not run** on update-after-submit. |
| `on_cancel` | `status = Cancelled`. |

Status comes from `docstatus` and `reply_result`: Draft → Sent → Confirmed/Disputed,
or Cancelled. **"No Reply" is not stored.** The list view and the report derive it
when the letter is Sent and `letter_date + reply_within_days` is before today.

---

## 3. Figures (`figures.py`)

**Imports only `frappe` and `erpnext`.** `nepal_compliance` is used only when it
is installed (summary fields, VAT accounts, BS dates).

- **`get_figures(company, party_type, party, from, to, linked_party)`**
  - Puts the party and its linked party on their Customer and Supplier sides.
  - Sales come from the Customer side, purchases from the Supplier side.
  - Adds the balances.
- **`get_turnover()`**: submitted invoices in the period; returns net off because
  their amounts are negative.
  - **Preferred source**: nepal_compliance's stored summary fields `taxable_amount`,
    `vat_amount` and `non_taxable_amount`, multiplied by `conversion_rate`.
  - **Fallback**, used when those fields are missing or all zero:
    - VAT is the sum of tax rows posted to the company's VAT accounts, taken from
      `nepal_compliance.utils.vat_accounts`. On purchases, "Deduct" rows count
      negative. Without nepal_compliance, VAT is the invoice's
      `base_total_taxes_and_charges`, so TDS and other taxes would count as VAT.
    - Taxable is the net amount of item rows not flagged `is_nontaxable_item`.
    - An invoice with no VAT, or a PAN / abbreviated bill, is entirely non-taxable.
  - **Total** = taxable + VAT + non-taxable. It matches what the letter prints.
- **`get_balances(company, parties, from, to)`**
  - Reads GL Entry for all the given parties together, so the result is
    **netted across both sides**.
  - Opening: `posting_date < from` **or** `is_opening = 'Yes'`.
  - Closing: everything up to `to`.
- **`find_linked_party(party_type, party)`**
  - Party Link first, in either direction.
  - Otherwise, exactly **one** enabled record on the other side with the same
    `tax_id`. Two or more matches return `None`.
- **`get_parties_above(company, party_type, from, to, threshold)`**
  - Customers are measured by Sales Invoice totals, suppliers by Purchase Invoice
    totals.
  - It uses the rounded total (the grand total when rounding is disabled), so **VAT
    is included**.
  - `threshold=None` returns every party; the report uses this to get turnover for
    everyone. `0` (the default) uses `get_threshold()`.
- **`get_threshold()`**: `balance_confirmation_threshold` from Nepal Compliance
  Settings, or `DEFAULT_THRESHOLD` (1,00,000) when empty. Never hard-code the limit.
- **`get_all_balances(company, from, to)`**: opening/closing for every customer and
  supplier in one grouped query (the report's book balance columns).
- **`get_linked_parties()`**: `find_linked_party` for every party at once (same
  rules, PAN matched exactly as stored); checked equal on all 6,355 parties.
- **`bs_fiscal_year_label(year_start_date)`**: `"2082/83"`, computed from the
  fiscal-year **start** date. Using the end date gave "2083".

---

## 4. One letter per party: `find_letter()`

`find_letter(company, fiscal_year, party_type, party, exclude=None)` returns the
live letter (`docstatus < 2`) that **names the party, or covers it as
`linked_party`**. It is used in four places:

| Where | Why |
|---|---|
| `validate_duplicate()` | Checks both `party` and `linked_party`, so a supplier can't get its own letter when its customer's letter covers it, and vice versa. |
| `set_party_details()` | Auto-links the other side only when that side has **no letter of its own**. Otherwise creating the customer letter would fail as a duplicate. |
| `get_or_make_letter()` | Opening from either the Customer or the Supplier returns the same letter. |
| `make_letters_above_threshold()` | Skips parties that are already covered. It runs **customers first**, so a pair ends up with the customer's letter. |

> **Gotcha:** `is_new()` checks `__islocal`, which `frappe.get_doc(dict)` does
> **not** set. An unsaved, uninserted document therefore skips the auto-link. Set
> `linked_party` yourself when rendering one in a script.

---

## 5. Whitelisted API

All paths are under
`nepal_compliance.nepal_compliance.doctype.balance_confirmation_letter.balance_confirmation_letter`.

| Method | Purpose |
|---|---|
| `get_default_fiscal_year(company)` | The **last completed** fiscal year for the company (the audit year); falls back to the latest year. Respects Fiscal Year Company rows. |
| `get_or_make_letter(party_type, party, company, fiscal_year=None, letter_head=None)` | The existing letter (a draft is re-saved, which refreshes its figures), or a new draft. |
| `get_threshold()` | The limit from Nepal Compliance Settings, for the JS defaults. |
| `make_letters_above_threshold(company, fiscal_year, threshold=None, letter_date=None, letter_head=None, party_type=None)` | Bulk drafts. Empty `party_type` means both types. Returns `{created, existing}`. |
| Doc method `refresh_figures()` | Draft only: recompute and save. |
| Doc method `record_reply(signed_copy, reply_result, reply_date, party_balance, reply_remarks)` | Stores the reply. **A draft is submitted** by this call. Frappe links the attached File to the letter on save. |
| Doc method `embed_private_images(html)` | Used by the print format: `/private/files` images become base64 data URIs. |

---

## 6. Status report (`report/balance_confirmation_status`)

A Script Report with `ref_doctype` Balance Confirmation Letter, for Accounts
Manager, Accounts User and Auditor.

1. **Turnover for every party** on both sides: `get_parties_above(..., None)`.
2. **Units**: one per letter for the year, keyed by both `party` and `linked_party`.
3. **Candidate parties with no letter**, customers first: those above the limit,
   plus, with **Show All Parties**, every party with turnover or a ledger balance.
   Each one is paired with its linked partner (`get_linked_parties()`) when the
   partner is already a letterless unit; a partner with its own letter stays
   separate. A letterless unit below the limit is **Below Limit**.
4. **Turnover and balance columns**: each unit gets **Sales** from its customer side,
   **Purchases** from its supplier side, and opening/closing **as per books** summed
   over both sides. "Closing on Letter" is the figure stored on the letter, which for
   a draft is as of its last save.
5. **Filters**:
   - **Party Type** keeps a unit when its letter's `party_type` matches, or when
     that side's turnover is above the threshold. A pair can therefore show under
     both filters.
   - **Signed Copy**: Received means Confirmed or Disputed; Not Received is
     everything else.
6. **Sort** by status (No Letter, Draft, No Reply, Sent, Disputed, Confirmed, Below
   Limit), then
   by the larger turnover. The summary boxes count the filtered rows.
7. **The JS**:
   - Prefills Fiscal Year through `get_default_fiscal_year`, again when the
     company changes.
   - Renders the status as an indicator pill and the signed copy as a **View** link.
   - Adds **Create Missing Letters**, which calls `make_letters_above_threshold`
     with the current filters.

Currency columns carry `"precision": 2` and turnover is rounded with `flt(total, 2)`.
Party columns are **Dynamic Link** columns whose options are the `party_type` and
`linked_party_type` row fields.

---

## 7. Client scripts

- **`party.js`**: loaded for both Customer and Supplier through `doctype_js`.
  - Registers each form once, guarded by `frappe._balance_confirmation_forms`.
  - The dialog prefills last fiscal year.
  - **Print** opens the print view; **Open Letter** opens the form.
- **Form JS**:
  - **Refresh Figures** on drafts.
  - **Upload Signed Copy / Update Reply** on drafts and submitted letters. On a
    draft the primary button reads **Submit with Reply**.
  - **View Signed Copy**.
  - Changing `fiscal_year` resets the dates and the label.
- **List JS**:
  - Indicators, including the derived **No Reply**.
  - **Create Letters**, with an optional Party Type and, for one Party Type, a
    **Parties** MultiSelectList: chosen parties go to
    `make_letters_above_threshold(parties=...)`, which drafts for just them
    (`_make_letters_for`) and ignores the limit.
  - **Status Report**.
- **Default year everywhere = last completed fiscal year.** With the current year as
  the default, users printed letters for a year with no invoices, and blank
  Taxable/VAT cells were the visible symptom.

---

## 8. Print format (major gotchas)

- **Chrome generator** (`"pdf_generator": "chrome"`) through print_designer, using
  the bundled `bench/chromium` headless_shell. wkhtmltopdf on this bench uses
  **unpatched Qt**, so:
  - `--footer-html` / `#footer-html` is ignored;
  - pages are smart-shrunk to about 79%.
- **Page size**: Print Settings `pdf_page_size` is a **60x40 mm label** on these
  sites. The format overrides it in two rules:
  1. `.print-format { page-size: A4; margin-*: … }`. Frappe reads these as PDF
     options.
  2. A later `.print-format { margin: 0 !important; … }`, which keeps those margins
     off the layout.
- **Footer**: a plain `position: fixed; bottom: 0` element (`.bcl-footer`). Don't use
  `#footer-html` with Chrome on a Jinja format, because print_designer then shortens
  the page.
- **Private letter-head images** don't load without a browser session (bulk print,
  email, scripts), so the format calls `doc.embed_private_images(letter_head)`.
  Calling public doc methods from Jinja is allowed.
- **Amounts** use `fmt_money(..., format="#,##,###.##")` (lakh grouping).
  Zero Taxable, VAT and Non-Taxable cells print blank, as in the original paper
  letter. Balances print `Dr`/`Cr`.
- **Dates**: the date line adds the BS date when the `format_bs` Jinja global exists
  (from nepal_compliance).
- **Render check from a script**:
  1. `frappe.get_print("Balance Confirmation Letter", doc=doc, print_format=…, as_pdf=True)`
  2. `pdftoppm -png` on the result.
  3. Open the PNG.

  Chromium can time out on start when the host is short of memory; just retry.

---

## 9. Install and deploy

- **`bench migrate`** syncs the DocType, reports and print format and runs
  `setup.after_migrate`.
- **Without a migrate** (live site):

  ```python
  frappe.reload_doc("nepal_compliance", "doctype", "balance_confirmation_letter", force=True)
  frappe.reload_doc("nepal_compliance", "print_format", "balance_confirmation_letter", force=True)
  frappe.reload_doc("nepal_compliance", "report", "balance_confirmation_status", force=True)
  frappe.reload_doc("nepal_compliance", "report", "party_ledger_(fy)", force=True)
  from nepal_compliance.balance_confirmation.setup import after_migrate; after_migrate()
  frappe.db.commit()
  ```

- **Code-only change** (`.py` / `.js`, no JSON):
  1. `bench --site <site> clear-cache`
  2. `touch sites/assets/assets.json`, so browsers refetch doctype JS.
  3. Restart the gunicorn master and the rq workers.
- Write schema-tolerant code: `figures.py` checks `meta.has_field` before reading
  optional fields.

---

## 10. History

Built in `yarsa_common` as its own **Balance Confirmation** module (own desk
sidebar). Moved into `nepal_compliance` on 2026-12-18: files filed under the Nepal
Compliance module, the old Module Def removed by `setup.remove_old_module`, links
added to the Accounting sidebar. Existing letters were untouched (same DocType name).

---

## 11. Testing done

All on test-split, inside transactions that were rolled back unless noted.

- **Figures:**
  - Opening and closing balances matched ERPNext `get_balance_on` for a customer
    plus its linked supplier.
  - Turnover totals matched invoice sums.
- **Rules and flows:**
  - Duplicate guard on both sides.
  - Submit → Sent.
  - `record_reply` on a draft submits it, attaches the file, and the status becomes
    Disputed.
  - Cancel and amend.
  - Bulk create for both types: 31 created, 3 existing, no party left without a
    letter.
  - `get_or_make_letter` from either side of a pair returns the same letter.
- **Report:**
  - Both / Customer / Supplier filters.
  - Received / Not Received.
  - Pairs; no party listed twice on live (read-only run).
- **Print:** one A4 page with and without a letter head, and both sides on one
  letter.
- **Desk UI:** driven in headless Chromium on test-split to capture the manual's
  screenshots. That covered the report, the list, the bulk dialog, the Customer
  menu and dialog, the draft and confirmed letters, and the reply dialog.
- **Not covered:** no automated tests yet.

## 12. Known limits and open points

- **webshop CSS leak:** the webshop app's web bundle sets `.placeholder { font-size: 72px }`.
  It leaks into desk, so empty Select filters in any report show huge grey labels.
  This isn't part of this module, but it shows on the status report.
- **Threshold:** sales and purchases are checked **separately**, VAT included. The
  threshold doesn't combine both sides of a pair.
- **Turnover column:** the report's turnover is always from the books, even for a
  submitted letter whose figures are frozen.
- **Ambiguous PANs:** one PAN on several suppliers pairs with nothing. Two unrelated
  records sharing a PAN pair wrongly; fix the master data.
- **Older test-split letters:** both sides of one pair can have their own letter,
  created before the both-sides duplicate rule. The report shows them as two rows.
- **Still open:** the Ref line prints `2082/83`, while the sample used `2082.83`.
- **Stamp and signature** (2026-12-18): the print format calls `get_print_seal(doc,
  "Balance Confirmation Letter")` (nepal_compliance `print_seal.py`), the same as the
  VAT invoice. Submitting sets `signed_by` to the session user; the row in Nepal
  Compliance Settings > Printing > Stamp & Signature turns each image on and sizes
  it. Drafts print neither. A copy of the format under a new name must change the
  name passed in the template.
