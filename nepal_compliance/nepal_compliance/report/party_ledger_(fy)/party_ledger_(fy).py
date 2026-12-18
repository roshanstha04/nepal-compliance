"""A party's ledger as we share it with the party, one section per fiscal year.

Each year opens with the balance brought forward, lists every voucher in our
books (cancelled ones left out), and closes with the balance carried forward.
A bill with TDS shows as two lines, the bill and the TDS, and bank payments carry
the bank's reference and memo. Import forwarder job numbers (FRLC...) found on
a bill, or on the bills a payment settled, lead the particulars.
"""

import re

import frappe
from frappe import _
from frappe.query_builder.functions import Min, Sum
from frappe.utils import flt, getdate, nowdate

JOB_NO = re.compile(r"FRLC\s*0*(\d+)(\s+\d{2}/\d{2})?")
INVOICE_DOCTYPES = ("Purchase Invoice", "Sales Invoice")
MAX_ITEM_NAMES = 4


def execute(filters: dict | None = None) -> tuple[list, list]:
	filters = frappe._dict(filters or {})
	columns = get_columns()
	if not (filters.company and filters.party_type and filters.party):
		return columns, []

	years = get_fiscal_years(filters)
	if not years:
		return columns, []

	data = []
	balance = get_balance_before(filters, years[0].year_start_date)
	for i, year in enumerate(years):
		to_date = min(getdate(year.year_end_date), getdate(nowdate()))
		label = fiscal_year_label(year)
		lines = get_lines(filters, year.year_start_date, to_date)

		data.append(
			{
				"particulars": _("Fiscal Year {0} ({1} to {2}{3})").format(
					label,
					frappe.format(year.year_start_date, "Date"),
					frappe.format(to_date, "Date"),
					_(", year still open") if to_date < getdate(year.year_end_date) else "",
				),
				"is_heading": 1,
				"bold": 1,
			}
		)
		opening_label = (
			_("Opening balance (brought forward from FY {0})").format(fiscal_year_label(years[i - 1]))
			if i
			else _("Opening balance")
		)
		data.append(balance_row(year.year_start_date, opening_label, balance, is_opening=1))

		total_debit = total_credit = 0.0
		for line in lines:
			balance += line["debit"] - line["credit"]
			total_debit += line["debit"]
			total_credit += line["credit"]
			data.append({**line, **split_balance(balance)})
		if not lines:
			data.append({"particulars": _("No entries in this fiscal year"), **split_balance(balance)})

		data.append(
			{
				"particulars": _("Total for FY {0}").format(label),
				"debit": total_debit,
				"credit": total_credit,
				**split_balance(balance),
				"is_total": 1,
				"bold": 1,
			}
		)
		closing_label = (
			_("Closing balance (carried forward)")
			if to_date == getdate(year.year_end_date)
			else _("Closing balance as on {0}").format(frappe.format(to_date, "Date"))
		)
		data.append(balance_row(to_date, closing_label, balance, is_closing=1))
		if i < len(years) - 1:
			data.append({})

	data[0].update(print_header(filters))
	return columns, data


def print_header(filters) -> dict:
	"""Company and party names with PAN, for the printed ledger."""
	company_pan = frappe.get_cached_value("Company", filters.company, "tax_id")
	name_field = "supplier_name" if filters.party_type == "Supplier" else "customer_name"
	party = frappe.db.get_value(filters.party_type, filters.party, [name_field, "tax_id"], as_dict=True) or {}
	return {
		"company_display": filters.company + (f" (PAN {company_pan})" if company_pan else ""),
		"party_display": (party.get(name_field) or filters.party).strip()
		+ (f" (PAN {party.get('tax_id')})" if party.get("tax_id") else ""),
	}


def get_columns() -> list[dict]:
	return [
		{"label": _("Date"), "fieldname": "posting_date", "fieldtype": "Date", "width": 100},
		{"label": _("Date (BS)"), "fieldname": "bs_date", "fieldtype": "Data", "width": 95},
		{"label": _("Voucher Type"), "fieldname": "voucher_type", "fieldtype": "Data", "hidden": 1},
		{
			"label": _("Our Voucher"),
			"fieldname": "voucher_no",
			"fieldtype": "Dynamic Link",
			"options": "voucher_type",
			"width": 170,
		},
		{"label": _("Bill No / Bank Ref"), "fieldname": "ref", "fieldtype": "Data", "width": 150},
		{"label": _("Bill Date"), "fieldname": "bill_date", "fieldtype": "Date", "width": 100},
		{"label": _("Particulars"), "fieldname": "particulars", "fieldtype": "Data", "width": 440},
		{"label": _("Debit"), "fieldname": "debit", "fieldtype": "Currency", "width": 120},
		{"label": _("Credit"), "fieldname": "credit", "fieldtype": "Currency", "width": 120},
		{"label": _("Balance"), "fieldname": "balance", "fieldtype": "Currency", "width": 130},
		{"label": _("Dr / Cr"), "fieldname": "dr_cr", "fieldtype": "Data", "width": 60},
	]


def get_fiscal_years(filters) -> list:
	"""Fiscal years from the chosen From year to the chosen To year.

	With both blank, the current fiscal year; with one blank, the same year as the other.
	"""
	from_year, to_year = resolve_fiscal_years(filters)
	years = frappe.get_all(
		"Fiscal Year",
		filters={"disabled": 0},
		fields=["name", "year_start_date", "year_end_date"],
		order_by="year_start_date",
	)
	if not (from_year and to_year):
		return []
	start = frappe.get_cached_value("Fiscal Year", from_year, "year_start_date")
	end = frappe.get_cached_value("Fiscal Year", to_year, "year_end_date")
	if getdate(start) > getdate(end):
		start, end = frappe.get_cached_value("Fiscal Year", to_year, "year_start_date"), frappe.get_cached_value(
			"Fiscal Year", from_year, "year_end_date"
		)
	return [
		y
		for y in years
		if getdate(y.year_end_date) >= getdate(start)
		and getdate(y.year_start_date) <= getdate(end)
		and getdate(y.year_start_date) <= getdate(nowdate())
	]


def resolve_fiscal_years(filters) -> tuple[str | None, str | None]:
	"""From and To fiscal years, each falling back to the other, and both to the current year."""
	from_year, to_year = filters.from_fiscal_year, filters.to_fiscal_year
	if not (from_year or to_year):
		from erpnext.accounts.utils import get_fiscal_year

		current = get_fiscal_year(nowdate(), company=filters.company, raise_on_missing=False)
		from_year = to_year = current[0] if current else None
	return from_year or to_year, to_year or from_year


def fiscal_year_label(year) -> str:
	"""Nepali fiscal year label such as 2082/83 where the dates can be converted, else the year's name."""
	bs = bs_date(year.year_start_date)
	if not bs:
		return year.name
	start = int(bs[:4])
	return f"{start}/{(start + 1) % 100:02d}"


def bs_date(date) -> str:
	if not date or "nepal_compliance" not in frappe.get_installed_apps():
		return ""
	from nepal_compliance.nepali_date_utils.nepali_date import format_bs

	return format_bs(getdate(date))


def get_balance_before(filters, date) -> float:
	gle = frappe.qb.DocType("GL Entry")
	result = (
		frappe.qb.from_(gle)
		.select(Sum(gle.debit - gle.credit))
		.where(
			(gle.company == filters.company)
			& (gle.party_type == filters.party_type)
			& (gle.party == filters.party)
			& (gle.is_cancelled == 0)
			& (gle.posting_date < date)
		)
	).run()
	return flt(result[0][0]) if result else 0.0


def balance_row(date, label: str, balance: float, **flags) -> dict:
	return {"posting_date": date, "particulars": label, **split_balance(balance), "bold": 1, **flags}


def split_balance(balance: float) -> dict:
	balance = flt(balance, 2)
	return {"balance": abs(balance), "dr_cr": "Dr" if balance > 0 else ("Cr" if balance < 0 else "")}


def get_lines(filters, from_date, to_date) -> list[dict]:
	gle = frappe.qb.DocType("GL Entry")
	vouchers = (
		frappe.qb.from_(gle)
		.select(
			gle.posting_date,
			gle.voucher_type,
			gle.voucher_no,
			Sum(gle.debit).as_("debit"),
			Sum(gle.credit).as_("credit"),
			Min(gle.creation).as_("created"),
		)
		.where(
			(gle.company == filters.company)
			& (gle.party_type == filters.party_type)
			& (gle.party == filters.party)
			& (gle.is_cancelled == 0)
			& (gle.posting_date >= from_date)
			& (gle.posting_date <= to_date)
		)
		.groupby(gle.posting_date, gle.voucher_type, gle.voucher_no)
		.orderby(gle.posting_date)
		.orderby(Min(gle.creation))
	).run(as_dict=True)

	lines = []
	for v in vouchers:
		base = {
			"posting_date": v.posting_date,
			"bs_date": bs_date(v.posting_date),
			"voucher_type": v.voucher_type,
			"voucher_no": v.voucher_no,
		}
		if v.voucher_type in INVOICE_DOCTYPES:
			lines.extend(invoice_lines(v, base, filters))
		elif v.voucher_type == "Payment Entry":
			lines.append(payment_line(v, base))
		elif v.voucher_type == "Journal Entry":
			lines.append(journal_line(v, base))
		else:
			lines.append({**base, "particulars": v.voucher_type, "debit": flt(v.debit), "credit": flt(v.credit)})
	return lines


def invoice_lines(v, base: dict, filters) -> list[dict]:
	is_purchase = v.voucher_type == "Purchase Invoice"
	fields = ["is_return", "return_against", "remarks"] + (["bill_no", "bill_date"] if is_purchase else [])
	inv = frappe.db.get_value(v.voucher_type, v.voucher_no, fields, as_dict=True)
	number = (inv.bill_no if is_purchase else v.voucher_no) or v.voucher_no
	job = job_no(inv.remarks)
	base = {**base, "ref": _("Bill {0}").format(inv.bill_no) if is_purchase and inv.bill_no else ""}
	if is_purchase:
		base["bill_date"] = inv.bill_date
	debit, credit = flt(v.debit), flt(v.credit)

	if inv.is_return:
		against = (
			frappe.db.get_value(v.voucher_type, inv.return_against, "bill_no") if is_purchase else None
		) or inv.return_against
		note = _("Debit note") if is_purchase else _("Credit note")
		return [{**base, "particulars": with_job(f"{note} against bill {against}", job), "debit": debit, "credit": credit}]

	main, other = (credit, debit) if is_purchase else (debit, credit)
	text = (_("Purchase bill {0}") if is_purchase else _("Sales invoice {0}")).format(number)
	if filters.show_items:
		items = item_names(v.voucher_type, v.voucher_no)
		if items:
			text += ": " + items
	lines = [
		{
			**base,
			"particulars": with_job(text, job),
			"debit": 0.0 if is_purchase else main,
			"credit": main if is_purchase else 0.0,
		}
	]
	if other:
		lines.append(
			{
				**base,
				"particulars": with_job(_("TDS deducted on bill {0}").format(number), job),
				"debit": other if is_purchase else 0.0,
				"credit": 0.0 if is_purchase else other,
			}
		)
	return lines


def item_names(doctype: str, name: str) -> str:
	names = list(
		dict.fromkeys(
			(n or "").strip()
			for n in frappe.get_all(
				f"{doctype} Item",
				filters={"parent": name, "parenttype": doctype},
				pluck="item_name",
				order_by="idx",
			)
		)
	)
	shown = ", ".join(names[:MAX_ITEM_NAMES])
	return shown + (" " + _("and {0} more").format(len(names) - MAX_ITEM_NAMES) if len(names) > MAX_ITEM_NAMES else "")


def payment_line(v, base: dict) -> dict:
	pe = frappe.db.get_value(
		"Payment Entry",
		v.voucher_no,
		["payment_type", "paid_from", "paid_to", "reference_no", "mode_of_payment"],
		as_dict=True,
	)
	account = pe.paid_from if pe.payment_type == "Pay" else pe.paid_to
	# "Nabil Bank - CA - 2070..." -> "Nabil Bank"
	account_name = (frappe.get_cached_value("Account", account, "account_name") or account).split(" - ")[0]
	memo, ref = bank_memo(v.voucher_no)
	if not ref and pe.reference_no and not pe.reference_no.startswith(("ACC-", "HASH")):
		ref = pe.reference_no
	text = (_("Payment from {0}") if pe.payment_type == "Pay" else _("Receipt into {0}")).format(account_name)
	if memo:
		text += f" ({memo})"
	return {
		**base,
		"ref": ref,
		"particulars": with_job(text, payment_job_nos(v.voucher_no)),
		"debit": flt(v.debit),
		"credit": flt(v.credit),
	}


def bank_memo(payment_entry: str) -> tuple[str, str]:
	"""Memo and reference from the bank statement line the payment is reconciled with."""
	parents = frappe.get_all(
		"Bank Transaction Payments",
		filters={"payment_document": "Payment Entry", "payment_entry": payment_entry, "parenttype": "Bank Transaction"},
		pluck="parent",
		limit=1,
	)
	if not parents:
		return "", ""
	desc = frappe.db.get_value("Bank Transaction", parents[0], "description") or ""
	memo = desc.split("/")[0].strip()
	ref = desc.split("|")[-1].strip().split("/")[0].strip() if "|" in desc else ""
	if memo.isdigit():
		ref, memo = ref or memo, ""
	return memo, ref


def payment_job_nos(payment_entry: str) -> str:
	"""Job numbers of the invoices this payment settled."""
	invoices = frappe.get_all(
		"Payment Ledger Entry",
		filters={"voucher_no": payment_entry, "delinked": 0, "against_voucher_no": ["!=", payment_entry]},
		fields=["against_voucher_type", "against_voucher_no"],
		distinct=True,
	)
	jobs = []
	for inv in invoices:
		field = "user_remark" if inv.against_voucher_type == "Journal Entry" else "remarks"
		if inv.against_voucher_type in (*INVOICE_DOCTYPES, "Journal Entry"):
			jobs.append(job_no(frappe.db.get_value(inv.against_voucher_type, inv.against_voucher_no, field)))
	return ", ".join(dict.fromkeys(j for j in jobs if j))


def journal_line(v, base: dict) -> dict:
	remark = frappe.db.get_value("Journal Entry", v.voucher_no, "user_remark") or ""
	job = job_no(remark)
	godown = re.search(r"(TIA[\w\-/]+)", remark)
	payment = re.search(r"ACC-PAY-\d+-\d+(?:-\d+)?", remark)
	if "transfer charge" in remark and payment:
		paid_on = frappe.db.get_value("Payment Entry", payment.group(0), "posting_date")
		text = _("NPR 8 bank transfer charge on our payment of {0} (you received the amount less NPR 8)").format(
			frappe.format(paid_on, "Date")
		)
		job = job or payment_job_nos(payment.group(0))
	elif godown:
		text = _("NTWCL godown bill {0} paid by you on our behalf").format(godown.group(1))
	else:
		text = remark[:150] or _("Journal Entry")
	return {**base, "particulars": with_job(text, job), "debit": flt(v.debit), "credit": flt(v.credit)}


def job_no(text: str | None) -> str:
	match = JOB_NO.search(text or "")
	return f"FRLC{int(match.group(1)):03d}{match.group(2) or ''}" if match else ""


def with_job(text: str, job: str) -> str:
	return f"{job} – {text}" if job else text
