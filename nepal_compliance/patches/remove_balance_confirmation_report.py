"""Remove the old "Balance Confirmation" report.

It listed every party's ledger totals from the first GL entry to the last, with no
fiscal year, so its opening balance was always zero, and one closing column showed
the balance negated. Balance Confirmation Status replaces it: its Show All Parties
option lists parties below the limit, with opening and closing balances for the
fiscal year.
"""

import frappe

REPORT = "Balance Confirmation"


def execute():
    if frappe.db.get_value("Report", REPORT, "module") != "Nepal Compliance":
        return
    frappe.delete_doc("Report", REPORT, ignore_permissions=True, force=True, ignore_missing=True)
