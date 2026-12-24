"""Send IRD register workbooks straight to the browser, never to the public files folder."""

from io import BytesIO

import frappe
from frappe.desk.query_report import get_report_doc


def check_ird_report_access(report_name):
    """Throw unless the user may open the report; whitelisting alone admits any logged-in user."""
    get_report_doc(report_name)


def send_ird_workbook(workbook, file_name):
    """Return the workbook as a download without leaving a copy on disk."""
    content = BytesIO()
    workbook.save(content)
    frappe.response["type"] = "binary"
    frappe.response["filename"] = file_name
    frappe.response["filecontent"] = content.getvalue()
