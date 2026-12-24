import frappe
from frappe import _
from frappe.utils import cint, flt, fmt_money

DEFAULT_CUSTOMER_TDS_RATE = 1.5
ON_SALES_INVOICE = "On Sales Invoice"


def _customer_tds_settings(company):
    """Return (rate, TDS Receivable Account) for one company."""
    settings = frappe.get_cached_doc("Nepal Compliance Settings")
    # a Single saved before this field existed stores it empty, which reads back as 0
    rate = flt(settings.get("customer_tds_rate")) or DEFAULT_CUSTOMER_TDS_RATE
    account = next(
        (row.get("tds_receivable_account") for row in settings.get("vat_accounts") or [] if row.company == company),
        None,
    )
    return rate, account


@frappe.whitelist()
def get_customer_tds_defaults(company: str | None = None, customer: str | None = None) -> dict:
    """Return one customer's TDS defaults, for the Payment Entry form."""
    rate, account = _customer_tds_settings(company)
    deducts = 0
    if customer:
        frappe.has_permission("Customer", "read", customer, throw=True)
        deducts, booking = frappe.db.get_value(
            "Customer", customer, ["deduct_tds_on_receipt", "customer_tds_booking"]
        ) or (0, None)
        # already booked with the invoice, so the receipt holds only the cash
        deducts = cint(cint(deducts) and booking != ON_SALES_INVOICE)
    return {"apply": deducts, "account": account, "rate": rate}


def allocate_with_tds(rows, pool, tds_by_invoice, precision=2):
    """Spread the cash ``pool`` over invoice rows in order, adding each invoice's withheld TDS.

    The withheld TDS settles part of an invoice without cash, so an invoice that receives
    any cash is allocated that cash plus its TDS. The TDS goes on the first such row of each
    invoice only. Returns one ``(allocated, tds)`` pair per row; cash left over stays unallocated.
    """
    result, applied = [], set()
    for row in rows:
        outstanding = flt(row.outstanding_amount, precision)
        tds = 0.0
        if row.reference_name not in applied:
            tds = min(flt(tds_by_invoice.get(row.reference_name), precision), outstanding)
        take = max(min(pool, flt(outstanding - tds, precision)), 0)
        if take <= 0:
            result.append((0.0, 0.0))
            continue
        if tds:
            applied.add(row.reference_name)
        pool = flt(pool - take, precision)
        result.append((flt(take + tds, precision), tds))
    return result


def _tds_by_invoice(doc, names, precision):
    """Return {invoice: (tds, conversion_rate)} for invoices whose TDS is still to be booked."""
    rate, account = _customer_tds_settings(doc.company)
    booked = set(
        frappe.get_all(
            "Payment Entry Reference",
            filters={
                "reference_doctype": "Sales Invoice",
                "reference_name": ["in", names],
                "docstatus": 1,
                "parent": ["!=", doc.name or ""],
                "customer_tds_amount": [">", 0],
            },
            pluck="reference_name",
        )
    )
    booked.update(
        frappe.get_all(
            "Journal Entry", filters={"customer_tds_invoice": ["in", names], "docstatus": 1}, pluck="customer_tds_invoice"
        )
    )
    booked.update(_booked_by_hand(names, account, doc.name))
    invoices = frappe.get_all(
        "Sales Invoice",
        filters={"name": ["in", names]},
        fields=["name", "is_return", "receive_without_tds", "taxable_amount", "conversion_rate"],
    )
    return {
        inv.name: (flt(flt(inv.taxable_amount) * rate / 100, precision), flt(inv.conversion_rate) or 1)
        for inv in invoices
        if not (inv.is_return or inv.receive_without_tds or inv.name in booked)
    }


def _booked_by_hand(names, account, payment_entry=None):
    """Return the invoices whose TDS sits in the TDS account without Apply Customer TDS.

    Either a deduction row added by hand, or a separate receipt straight into the account.
    """
    if not account:
        return []
    return frappe.db.sql(
        """
        select distinct ref.reference_name
        from `tabPayment Entry Reference` ref
        join `tabPayment Entry` pe on pe.name = ref.parent
        where ref.reference_doctype = 'Sales Invoice' and ref.reference_name in %(names)s
            and pe.docstatus = 1 and pe.name != %(payment_entry)s and ifnull(pe.customer_tds_amount, 0) = 0
            and (
                pe.paid_to = %(account)s
                or exists (
                    select 1 from `tabPayment Entry Deduction` d where d.parent = pe.name and d.account = %(account)s
                )
            )
        """,
        {"names": names, "account": account, "payment_entry": payment_entry or ""},
        pluck=True,
    )


def get_pending_customer_tds(company, invoices):
    """Return {invoice: TDS its customer will still withhold when paying it}.

    For apps that quote or collect a payment. Covers customers set to deduct TDS On Receipt; the
    TDS of the others is not withheld, or already off the outstanding amount.
    """
    _rate, account = _customer_tds_settings(company)
    if not invoices or not account:
        return {}
    customers = dict(
        frappe.get_all("Sales Invoice", filters={"name": ["in", list(invoices)]}, fields=["name", "customer"], as_list=True)
    )
    on_receipt = {
        c.name
        for c in frappe.get_all(
            "Customer",
            filters={"name": ["in", list(set(customers.values()))], "deduct_tds_on_receipt": 1},
            fields=["name", "customer_tds_booking"],
        )
        if c.customer_tds_booking != ON_SALES_INVOICE
    }
    names = [name for name, customer in customers.items() if customer in on_receipt]
    if not names:
        return {}
    pending = _tds_by_invoice(frappe._dict(company=company), names, 2)
    return {name: tds for name, (tds, _exchange_rate) in pending.items() if tds}


def set_customer_tds_on_receipt(doc, cash_by_invoice):
    """Have an app's new Payment Entry book the TDS its customer withheld, if any.

    cash_by_invoice is the money received for each invoice; apply_customer_tds adds the TDS on
    top when the entry is saved, and keeps this split.
    """
    if not get_pending_customer_tds(doc.company, list(cash_by_invoice)):
        return
    doc.apply_customer_tds = 1
    doc.tds_receivable_account = _customer_tds_settings(doc.company)[1]
    doc.flags.customer_tds_cash = cash_by_invoice


def allocate_cash_with_tds(rows, cash_by_invoice, tds_by_invoice, precision=2):
    """Like allocate_with_tds, for cash already split per invoice.

    TDS is only what the cash leaves open, so an invoice paid in full holds none. An invoice may
    have a row per payment term; they are filled in order.
    """
    open_by_invoice = {}
    for row in rows:
        open_by_invoice[row.reference_name] = open_by_invoice.get(row.reference_name, 0.0) + flt(row.outstanding_amount, precision)
    cash_left, tds_left = {}, {}
    for name, outstanding in open_by_invoice.items():
        cash = min(flt(cash_by_invoice.get(name), precision), flt(outstanding, precision))
        cash_left[name] = cash
        short = flt(outstanding - cash, precision)
        tds = min(flt(tds_by_invoice.get(name), precision), short) if cash else 0.0
        # the customer pays in whole paisa: the fraction goes to the TDS, so the invoice closes
        tds_left[name] = short if tds and short - tds < 0.01 else tds

    result = []
    for row in rows:
        name, outstanding = row.reference_name, flt(row.outstanding_amount, precision)
        tds = min(tds_left[name], outstanding)
        cash = min(cash_left[name], flt(outstanding - tds, precision))
        tds_left[name] = flt(tds_left[name] - tds, precision)
        cash_left[name] = flt(cash_left[name] - cash, precision)
        result.append((flt(cash + tds, precision), tds))
    return result


def _open_rows(rows, precision=2):
    """Return the rows with what each can still take, an invoice split by payment term included.

    ERPNext fills a payment term row with the outstanding of the whole invoice when it saves,
    so the open amount of the term is read from the payment schedule.
    """
    names = list({r.reference_name for r in rows if r.get("payment_term")})
    if not names:
        return rows
    invoices = {
        d.name: d
        for d in frappe.get_all(
            "Sales Invoice",
            filters={"name": ["in", names]},
            fields=["name", "outstanding_amount", "currency", "party_account_currency", "conversion_rate"],
        )
    }
    terms = {
        (d.parent, d.payment_term): flt(d.outstanding)
        for d in frappe.get_all(
            "Payment Schedule",
            filters={"parenttype": "Sales Invoice", "parent": ["in", names]},
            fields=["parent", "payment_term", "outstanding"],
        )
    }
    left = {name: flt(d.outstanding_amount, precision) for name, d in invoices.items()}
    result = []
    for row in rows:
        name, amount = row.reference_name, flt(row.outstanding_amount, precision)
        term = (name, row.get("payment_term"))
        if name in invoices and term in terms:
            invoice = invoices[name]
            rate = 1 if invoice.currency == invoice.party_account_currency else flt(invoice.conversion_rate) or 1
            amount = min(flt(terms[term] * rate, precision), left[name])
            left[name] = flt(left[name] - amount, precision)
        result.append(frappe._dict(reference_name=name, outstanding_amount=amount))
    return result


def apply_customer_tds(doc, method=None):
    """Book the TDS a customer withheld as a Payment Entry deduction (before_validate).

    Runs before ERPNext's validate so its own totals and difference amount include the
    deduction. Only the first submitted receipt against an invoice books that invoice's TDS.
    With Write Off Short Payment ticked, every invoice is allocated in full and the cash not
    received is booked to the Company's Write Off Account, so the invoices end up Paid.
    """
    if doc.get("payment_type") != "Receive" or doc.get("party_type") != "Customer":
        return

    before = doc.get_doc_before_save()
    tds_accounts = {doc.get("tds_receivable_account"), before and before.get("tds_receivable_account")} - {None, ""}
    deductions = doc.get("deductions") or []
    kept = [d for d in deductions if d.account not in tds_accounts and not d.get("is_short_payment_write_off")]
    removed = len(kept) != len(deductions)
    doc.set("deductions", kept)
    for idx, row in enumerate(kept, 1):
        row.idx = idx

    references = doc.get("references") or []
    for row in references:
        row.customer_tds_amount = 0
    doc.customer_tds_amount = 0
    rows = [r for r in references if r.reference_doctype == "Sales Invoice" and flt(r.outstanding_amount) > 0]
    apply = cint(doc.get("apply_customer_tds")) and doc.get("tds_receivable_account")
    write_off = cint(doc.get("write_off_short_payment"))
    if not rows or not (apply or write_off or removed):
        return

    precision = cint(doc.precision("allocated_amount", "references")) or 2
    tds_by_invoice = _tds_by_invoice(doc, list({r.reference_name for r in rows}), precision) if apply else {}

    row_ids = {id(r) for r in rows}
    exchange_rate = flt(doc.get("source_exchange_rate")) or 1
    pool = flt(doc.paid_amount) + sum(flt(d.amount) for d in kept if not d.get("is_exchange_gain_loss")) / exchange_rate
    pool -= sum(flt(r.allocated_amount) for r in references if id(r) not in row_ids)

    amounts = {name: tds for name, (tds, _rate) in tds_by_invoice.items()}
    open_rows = _open_rows(rows, precision)
    pool = flt(pool, precision)
    # enough to settle every invoice in full; what the cash does not cover is written off
    cash = max(pool, sum(flt(r.outstanding_amount, precision) for r in open_rows)) if write_off else pool
    total, invoices, settled = 0.0, [], 0.0
    cash_by_invoice = (doc.get("flags") or {}).get("customer_tds_cash")
    if cash_by_invoice:
        allocations = allocate_cash_with_tds(open_rows, cash_by_invoice, amounts, precision)
    else:
        allocations = allocate_with_tds(open_rows, cash, amounts, precision)
    for row, (allocated, tds) in zip(rows, allocations):
        row.allocated_amount = allocated
        settled += allocated - tds
        if tds:
            row.customer_tds_amount = flt(tds * tds_by_invoice[row.reference_name][1], precision)
            total += row.customer_tds_amount
            if row.reference_name not in invoices:
                invoices.append(row.reference_name)

    doc.customer_tds_amount = flt(total, precision)
    if total:
        doc.append(
            "deductions",
            {
                "account": doc.tds_receivable_account,
                "cost_center": doc.get("cost_center") or frappe.get_cached_value("Company", doc.company, "cost_center"),
                "amount": doc.customer_tds_amount,
                "description": _("TDS withheld by customer on {0}").format(", ".join(invoices)),
            },
        )

    if not write_off:
        return
    company = frappe.get_cached_value(
        "Company",
        doc.company,
        ["write_off_account", "write_off_cost_center", "cost_center", "default_currency"],
        as_dict=True,
    )
    # defaults to the Company's Write Off Account; the form shows it once the box is ticked
    account = doc.get("short_payment_write_off_account") or company.write_off_account
    doc.short_payment_write_off_account = account
    short = flt(settled - pool, precision)
    if short <= 0:
        return
    if not account:
        frappe.throw(_("Select a Short Payment Write Off Account to write off the short payment"))
    amount = flt(short * exchange_rate, precision)
    limit = flt(frappe.get_cached_doc("Nepal Compliance Settings").get("max_short_payment_write_off"))
    if limit and amount > limit:
        frappe.throw(
            _("Short payment of {0} is more than the Maximum Short Payment Write Off of {1} in Nepal Compliance Settings").format(
                fmt_money(amount, currency=company.default_currency), fmt_money(limit, currency=company.default_currency)
            )
        )
    doc.append(
        "deductions",
        {
            "account": account,
            "cost_center": company.write_off_cost_center or doc.get("cost_center") or company.cost_center,
            "amount": amount,
            "description": _("Short payment written off on {0}").format(", ".join(dict.fromkeys(r.reference_name for r in rows))),
            "is_short_payment_write_off": 1,
        },
    )


@frappe.whitelist()
def calculate_customer_tds(doc: str | dict) -> dict:
    """Net the customer's withheld TDS off a draft Payment Entry's paid amount, for the form.

    Paid amount plus the TDS already netted off is what the receipt settles, so the TDS is
    handed back first and the new TDS taken off after: ticking Apply Customer TDS lowers the
    paid amount by the TDS, unticking restores it, and calling it again changes nothing.
    """
    doc = frappe.get_doc(frappe.parse_json(doc))
    doc.check_permission("create" if doc.is_new() else "write")
    exchange_rate = flt(doc.get("source_exchange_rate")) or 1
    precision = doc.precision("paid_amount")
    doc.paid_amount = flt(flt(doc.paid_amount) + flt(doc.customer_tds_amount) / exchange_rate, precision)
    apply_customer_tds(doc)
    doc.paid_amount = flt(flt(doc.paid_amount) - flt(doc.customer_tds_amount) / exchange_rate, precision)
    # the form copies Received Amount back into Paid Amount whenever an exchange rate arrives
    # for same-currency accounts, so a stale Received Amount would undo the netting
    if doc.get("paid_to_account_currency") in (None, "", doc.get("paid_from_account_currency")):
        doc.received_amount = doc.paid_amount
    # a draft made from an invoice has no exchange rates until Paid To is set, and ERPNext's
    # set_amounts divides by them; the form recalculates the totals once the rates arrive
    if flt(doc.get("source_exchange_rate")) and flt(doc.get("target_exchange_rate")):
        # ERPNext sets the party account fields on load only for a saved document, and
        # set_amounts reads party_account_currency, so an unsaved receipt needs them set here
        doc.setup_party_account_field()
        doc.set_amounts()
    return doc.as_dict()


def _booked_with_invoice(name):
    """Return the submitted journals that hold the customer TDS of one invoice or credit note."""
    return frappe.get_all("Journal Entry", filters={"customer_tds_invoice": name, "docstatus": 1}, pluck="name")


def _booked_on_receipt(name):
    return frappe.db.exists(
        "Payment Entry Reference",
        {
            "reference_doctype": "Sales Invoice",
            "reference_name": name,
            "docstatus": 1,
            "customer_tds_amount": [">", 0],
        },
    )


def _should_book_with_invoice(doc):
    if doc.is_return:
        # reverse only what was booked with the original invoice, whatever the customer is set to now
        return bool(doc.return_against and _booked_with_invoice(doc.return_against))
    if doc.get("receive_without_tds") or doc.is_opening == "Yes" or doc.is_pos:
        return False
    customer = frappe.db.get_value(
        "Customer", doc.customer, ["deduct_tds_on_receipt", "customer_tds_booking"], as_dict=True
    )
    return bool(
        customer
        and cint(customer.deduct_tds_on_receipt)
        and customer.customer_tds_booking == ON_SALES_INVOICE
        and not _booked_on_receipt(doc.name)
    )


def tds_party_rows(tds, outstanding, invoice, is_return=False):
    """Split the customer's side of the journal between the invoice and an unallocated credit.

    Advances can leave less open on the invoice than the TDS. ERPNext refuses to settle more
    than is open, so the rest stays on the customer's account as an advance.
    """
    if is_return:
        return [{"debit_in_account_currency": tds, "reference_type": "Sales Invoice", "reference_name": invoice}]
    # whole paisa, never above what is open
    against = max(int(flt(min(tds, flt(outstanding)) * 100, 4)) / 100, 0)
    rows = []
    if against:
        rows.append(
            {"credit_in_account_currency": against, "reference_type": "Sales Invoice", "reference_name": invoice}
        )
    if flt(tds - against, 2):
        rows.append({"credit_in_account_currency": flt(tds - against, 2), "is_advance": "Yes"})
    return rows


def book_tds_on_sales_invoice(doc, method=None):
    """Move the TDS a customer will withhold from Debtors to TDS Receivable (on_submit).

    Dated the invoice's posting date. A credit note reverses its share. The invoice is not
    submitted when the TDS cannot be booked, so none is missed silently.
    """
    if _booked_with_invoice(doc.name) or not _should_book_with_invoice(doc):
        return
    rate, account = _customer_tds_settings(doc.company)
    tds = flt(abs(flt(doc.taxable_amount)) * rate / 100, 2)
    if not tds:
        return
    if not account:
        frappe.throw(
            _("Set the TDS Receivable Account of {0} in the VAT Accounts table of Nepal Compliance Settings").format(
                doc.company
            ),
            title=_("Customer TDS"),
        )

    company_currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    exchange_rate = flt(doc.conversion_rate) or 1
    # the customer's row is in the currency of the Debtors account, the TDS row in the company's
    party_rate = 1 if doc.party_account_currency == company_currency else exchange_rate
    party_tds = flt(tds * exchange_rate / party_rate, 2)
    base_tds = flt(party_tds * party_rate, 2)

    invoice = doc.name
    if doc.is_return and not doc.get("update_outstanding_for_self"):
        invoice = doc.return_against
    outstanding = frappe.db.get_value("Sales Invoice", invoice, "outstanding_amount")
    side = "credit_in_account_currency" if doc.is_return else "debit_in_account_currency"
    cost_center = doc.cost_center or frappe.get_cached_value("Company", doc.company, "cost_center")
    party = {
        "account": doc.debit_to,
        "party_type": "Customer",
        "party": doc.customer,
        "exchange_rate": party_rate,
        "cost_center": cost_center,
    }
    title = _("Customer TDS reversal - {0}") if doc.is_return else _("Customer TDS - {0}")
    journal = frappe.get_doc(
        {
            "doctype": "Journal Entry",
            "voucher_type": "Journal Entry",
            "company": doc.company,
            "posting_date": doc.posting_date,
            "multi_currency": cint(party_rate != 1),
            "title": title.format(doc.name),
            "customer_tds_invoice": doc.name,
            "cheque_no": doc.name,
            "cheque_date": doc.posting_date,
            "user_remark": _("{0}% TDS withheld by customer on {1}").format(rate, doc.name),
            "accounts": [
                {"account": account, side: base_tds, "cost_center": cost_center},
                *({**party, **row} for row in tds_party_rows(party_tds, outstanding, invoice, doc.is_return)),
            ],
        }
    )
    # whoever may submit the invoice also books its TDS
    journal.flags.ignore_permissions = True
    journal.insert()
    journal.submit()
    frappe.msgprint(_("TDS booked in Journal Entry {0}").format(journal.name), alert=True)


def cancel_tds_of_sales_invoice(doc, method=None):
    """Cancel the TDS journal together with its invoice or credit note (before_cancel)."""
    for name in _booked_with_invoice(doc.name):
        journal = frappe.get_doc("Journal Entry", name)
        journal.flags.ignore_permissions = True
        journal.cancel()


def update_tds_of_sales_invoice(doc, method=None):
    """Follow a change of Receive Without TDS on a submitted invoice (on_update_after_submit)."""
    before = doc.get_doc_before_save()
    if doc.is_return or not before or cint(before.receive_without_tds) == cint(doc.receive_without_tds):
        return
    if not doc.receive_without_tds:
        book_tds_on_sales_invoice(doc)
        return
    if not _booked_with_invoice(doc.name):
        return
    returns = frappe.get_all("Sales Invoice", filters={"return_against": doc.name, "docstatus": 1}, pluck="name")
    if any(_booked_with_invoice(name) for name in returns):
        frappe.throw(_("Part of this invoice's TDS was reversed by a credit note. Cancel the credit note first."))
    cancel_tds_of_sales_invoice(doc)
