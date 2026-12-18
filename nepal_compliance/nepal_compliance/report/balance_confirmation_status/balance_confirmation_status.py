"""Which parties have returned a signed balance confirmation for the year, and which have not.

One row per party that needs a letter (sales or purchases above the limit in Nepal
Compliance Settings) or already has one. With **Show All Parties**, every customer
and supplier with turnover in the year or a ledger balance is listed too, those
below the limit as "Below Limit". A customer that is also a supplier (the letter's
linked party, or Party Link / same PAN) is one row with both sides, as it gets one
letter.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, nowdate

from nepal_compliance.balance_confirmation import figures as bc

PARTY_TYPES = ("Customer", "Supplier")
# pending first, in the order they need chasing
STATUS_ORDER = ("No Letter", "Draft", "No Reply", "Sent", "Disputed", "Confirmed", "Below Limit")
RECEIVED = ("Confirmed", "Disputed")
LETTER_FIELDS = [
	"name", "party_type", "party", "linked_party_type", "linked_party", "status", "letter_date",
	"reply_within_days", "closing_balance", "party_balance", "reply_result", "reply_date", "signed_copy",
]


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not (filters.company and filters.fiscal_year):
		return get_columns(), []

	start, end = frappe.get_cached_value("Fiscal Year", filters.fiscal_year, ["year_start_date", "year_end_date"])
	end = min(getdate(end), getdate(nowdate()))
	threshold = flt(filters.threshold) or bc.get_threshold()
	all_parties = bool(filters.all_parties)

	# turnover of every party, VAT included: customers by sales, suppliers by purchases
	turnover = {
		pt: {r.party: flt(r.total, 2) for r in bc.get_parties_above(filters.company, pt, start, end, None)}
		for pt in PARTY_TYPES
	}
	balances = bc.get_all_balances(filters.company, start, end)
	# the parties to list besides those with a letter
	candidates = {
		pt: [party for party, total in turnover[pt].items() if flt(total) > threshold] for pt in PARTY_TYPES
	}
	if all_parties:
		for pt in PARTY_TYPES:
			seen = set(candidates[pt])
			candidates[pt] += [p for p, total in turnover[pt].items() if p not in seen and flt(total)]
			seen = set(candidates[pt])
			candidates[pt] += [
				party for (bpt, party), (opening, closing) in balances.items()
				if bpt == pt and party not in seen and (opening or closing)
			]
	units = get_units(filters.company, filters.fiscal_year, candidates)
	set_party_details(units)

	data = []
	for u in units:
		u.sales = turnover["Customer"].get(u.customer)
		u.purchases = turnover["Supplier"].get(u.supplier)
		sides = [b for b in (balances.get(("Customer", u.customer)), balances.get(("Supplier", u.supplier))) if b]
		u.books_opening = flt(sum(b[0] for b in sides), 2)
		u.books_closing = flt(sum(b[1] for b in sides), 2)
		if not u.status:
			needs_letter = max(flt(u.sales), flt(u.purchases)) > threshold
			u.status = "No Letter" if needs_letter else "Below Limit"
		if filters.party_type and not involves(u, filters.party_type, threshold, all_parties):
			continue
		if filters.signed_copy == "Received" and u.status not in RECEIVED:
			continue
		if filters.signed_copy == "Not Received" and u.status in RECEIVED:
			continue
		data.append(u)
	data.sort(key=lambda u: (STATUS_ORDER.index(u.status), -max(flt(u.sales), flt(u.purchases))))
	return get_columns(), data, None, None, get_summary(data)


def get_units(company, fiscal_year, candidates):
	"""One unit per letter, then one per candidate party that no letter covers, paired
	with its other side (a customer's supplier) when that has no letter either."""
	units, by_party = [], {}
	links = bc.get_linked_parties()

	def add(unit):
		units.append(unit)
		for key in ((unit.party_type, unit.party), (unit.linked_party_type, unit.linked_party)):
			if key[1]:
				by_party.setdefault(key, unit)

	for letter in frappe.get_all(
		"Balance Confirmation Letter",
		filters={"company": company, "fiscal_year": fiscal_year, "docstatus": ["<", 2]},
		fields=LETTER_FIELDS,
		order_by="creation",
	):
		add(frappe._dict(
			party_type=letter.party_type,
			party=letter.party,
			linked_party_type=letter.linked_party_type if letter.linked_party else None,
			linked_party=letter.linked_party,
			letter=letter.name,
			status=letter_status(letter),
			letter_date=letter.letter_date,
			closing_balance=letter.closing_balance,
			party_balance=letter.party_balance if letter.reply_result == "Disputed" else None,
			reply_date=letter.reply_date,
			signed_copy=letter.signed_copy,
		))

	# customers first, as Create Missing Letters makes them: a pair gets the customer's letter
	for pt in PARTY_TYPES:
		other = bc.OTHER_PARTY_TYPE[pt]
		for party in candidates[pt]:
			if (pt, party) in by_party:
				continue
			linked = links.get((pt, party))
			if linked and (other, linked) in by_party:
				pair = by_party[(other, linked)]
				if not pair.letter and not pair.linked_party:
					pair.update(linked_party_type=pt, linked_party=party)
					by_party[(pt, party)] = pair
					continue
				linked = None  # the other side has a letter of its own
			add(frappe._dict(party_type=pt, party=party, linked_party_type=other if linked else None, linked_party=linked))

	for u in units:
		sides = {u.party_type: u.party, u.linked_party_type: u.linked_party}
		u.customer, u.supplier = sides.get("Customer"), sides.get("Supplier")
	return units


def involves(unit, party_type, threshold, all_parties=False):
	"""The unit belongs under a Customer/Supplier filter when that side is its letter's
	party, or that side's turnover is above the limit (or, showing all parties, when
	it has that side at all)."""
	if unit.party_type == party_type:
		return True
	if all_parties:
		return bool(unit.customer if party_type == "Customer" else unit.supplier)
	return flt(unit.sales if party_type == "Customer" else unit.purchases) > threshold


def letter_status(letter):
	if letter.status == "Sent" and getdate(add_days(letter.letter_date, letter.reply_within_days or 15)) < getdate(nowdate()):
		return "No Reply"
	return letter.status


def set_party_details(units):
	for pt in PARTY_TYPES:
		names = {u.party for u in units if u.party_type == pt}
		if not names:
			continue
		name_field = "customer_name" if pt == "Customer" else "supplier_name"
		details = {
			p.name: p
			for p in frappe.get_all(pt, filters={"name": ["in", list(names)]}, fields=["name", name_field, "tax_id"])
		}
		for u in units:
			if u.party_type == pt and u.party in details:
				u.party_name = details[u.party].get(name_field)
				u.tax_id = details[u.party].tax_id


def get_summary(rows):
	count = lambda *statuses: sum(1 for r in rows if r.status in statuses)
	below = count("Below Limit")
	return [
		{"label": _("Parties"), "value": len(rows), "datatype": "Int"},
		{"label": _("Confirmed"), "value": count("Confirmed"), "datatype": "Int", "indicator": "Green"},
		{"label": _("Disputed"), "value": count("Disputed"), "datatype": "Int", "indicator": "Orange"},
		{"label": _("Awaiting Reply"), "value": count("Sent", "No Reply"), "datatype": "Int", "indicator": "Blue"},
		{"label": _("Not Sent"), "value": count("No Letter", "Draft"), "datatype": "Int", "indicator": "Red"},
	] + ([{"label": _("Below Limit"), "value": below, "datatype": "Int", "indicator": "Grey"}] if below else [])


def get_columns():
	return [
		{"fieldname": "party_type", "label": _("Party Type"), "fieldtype": "Data", "width": 90},
		{"fieldname": "party", "label": _("Party"), "fieldtype": "Dynamic Link", "options": "party_type", "width": 160},
		{"fieldname": "party_name", "label": _("Name"), "fieldtype": "Data", "width": 200},
		{"fieldname": "tax_id", "label": _("PAN"), "fieldtype": "Data", "width": 100},
		{"fieldname": "linked_party", "label": _("Also"), "fieldtype": "Dynamic Link", "options": "linked_party_type", "width": 140},
		{"fieldname": "sales", "label": _("Sales (VAT incl.)"), "fieldtype": "Currency", "precision": 2, "width": 130},
		{"fieldname": "purchases", "label": _("Purchases (VAT incl.)"), "fieldtype": "Currency", "precision": 2, "width": 130},
		{"fieldname": "books_opening", "label": _("Opening as per Books (Dr +)"), "fieldtype": "Currency", "precision": 2, "width": 140},
		{"fieldname": "books_closing", "label": _("Closing as per Books (Dr +)"), "fieldtype": "Currency", "precision": 2, "width": 140},
		{"fieldname": "status", "label": _("Confirmation"), "fieldtype": "Data", "width": 120},
		{"fieldname": "letter", "label": _("Letter"), "fieldtype": "Link", "options": "Balance Confirmation Letter", "width": 170},
		{"fieldname": "letter_date", "label": _("Letter Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "closing_balance", "label": _("Closing on Letter (Dr +)"), "fieldtype": "Currency", "precision": 2, "width": 140},
		{"fieldname": "party_balance", "label": _("Balance as per Party"), "fieldtype": "Currency", "precision": 2, "width": 140},
		{"fieldname": "reply_date", "label": _("Reply Date"), "fieldtype": "Date", "width": 100},
		{"fieldname": "signed_copy", "label": _("Signed Copy"), "fieldtype": "Data", "width": 100},
	]
