import frappe

from nepal_compliance.custom_field import create_custom_fields

DESCRIPTIONS = {
    "Customer-deduct_tds_on_receipt": (
        "Customer withholds TDS when paying a Sales Invoice. It is booked to the TDS Receivable Account set in "
        "Nepal Compliance Settings, at the Customer TDS Rate on the invoice's Taxable Amount."
    ),
    "Sales Invoice-receive_without_tds": (
        "Tick when the customer pays this bill in full although 'Customer Deducts TDS' is enabled on the Customer."
    ),
}


def execute():
    """Add the fields that book customer TDS on the Sales Invoice, and update two descriptions.

    create_custom_fields re-syncs only the label of a field that already exists.
    """
    create_custom_fields(quiet=True)
    for name, description in DESCRIPTIONS.items():
        if frappe.db.exists("Custom Field", name):
            frappe.db.set_value("Custom Field", name, "description", description)
    for doctype in ("Customer", "Sales Invoice", "Journal Entry"):
        frappe.clear_cache(doctype=doctype)
