"""Site setup for Balance Confirmation, run after every migrate.

The letters, the status report and the FY party ledger belong to the Nepal Compliance module,
and accountants reach them from the Accounting sidebar. That sidebar is ERPNext's, so the links
go into the site's sidebar layer, the same place a user's own sidebar edits go, instead of into
ERPNext's files.
"""

import frappe

# The module this feature used to have of its own (in yarsa_common).
OLD_MODULE = "Balance Confirmation"

ACCOUNTING_MODULE = "Accounts"
SIDEBAR_ITEMS = (
	{"type": "Section Break", "label": "Balance Confirmation", "icon": "mail-check", "indent": 1},
	{
		"type": "Link",
		"label": "Confirmation Letters",
		"link_type": "DocType",
		"link_to": "Balance Confirmation Letter",
		"child": 1,
	},
	{
		"type": "Link",
		"label": "Confirmation Status",
		"link_type": "Report",
		"link_to": "Balance Confirmation Status",
		"child": 1,
	},
	{
		"type": "Link",
		"label": "Party Ledger (FY)",
		"link_type": "Report",
		"link_to": "Party Ledger (FY)",
		"child": 1,
	},
)


def after_migrate():
	remove_old_module()
	add_to_accounting_sidebar()


def remove_old_module():
	"""Drop the old module once nothing is filed under it, so its sidebar disappears."""
	if not frappe.db.exists("Module Def", OLD_MODULE):
		return

	for doctype in ("DocType", "Report", "Print Format", "Page", "Workspace"):
		if frappe.db.exists(doctype, {"module": OLD_MODULE}):
			return

	# Deleted directly: its on_trash would try to edit the old app's modules.txt in
	# developer mode, and there are no sidebars or customizations to cascade to.
	frappe.db.delete("Module Def", OLD_MODULE)


def add_to_accounting_sidebar():
	if not frappe.db.exists("Module Def", ACCOUNTING_MODULE):
		return

	from frappe.desk.doctype.custom_sidebar.custom_sidebar import add_site_sidebar_item

	# Skips an item the site layer already holds, so this is safe on every migrate.
	for item in SIDEBAR_ITEMS:
		add_site_sidebar_item(ACCOUNTING_MODULE, item)
