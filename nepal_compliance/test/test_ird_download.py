import unittest
from importlib import import_module
from io import BytesIO
from unittest.mock import patch

import frappe
import openpyxl

from nepal_compliance import ird_download

REPORTS = "nepal_compliance.nepal_compliance.report"
EXPORTS = (
    ("sales_register_ird", "generate_ird_sales_register_excel"),
    ("sales_return_register_ird", "generate_ird_sales_register_excel"),
    ("purchase_register_ird", "generate_ird_purchase_register_excel"),
    ("purchase_register_ird", "generate_ird_prior_fy_purchase_register_excel"),
    ("purchase_return_register_ird", "generate_ird_purchase_register_excel"),
)


class TestIrdDownload(unittest.TestCase):
    def test_workbook_is_streamed_not_stored(self):
        workbook = openpyxl.Workbook()
        workbook.active["A1"] = "register"
        response = frappe._dict()
        with patch.object(ird_download.frappe, "response", response):
            result = ird_download.send_ird_workbook(workbook, "IRD_Sales_Register.xlsx")

        self.assertIsNone(result)
        self.assertEqual(response.type, "binary")
        self.assertEqual(response.filename, "IRD_Sales_Register.xlsx")
        saved = openpyxl.load_workbook(BytesIO(response.filecontent))
        self.assertEqual(saved.active["A1"].value, "register")

    def test_every_export_checks_report_access_before_reading_data(self):
        for report, method in EXPORTS:
            module = import_module(f"{REPORTS}.{report}.download_ird_format")
            with self.subTest(method=f"{report}.{method}"), patch.object(
                module, "check_ird_report_access", side_effect=frappe.PermissionError
            ), patch(f"{REPORTS}.{report}.{report}.get_data") as get_data:
                self.assertRaises(frappe.PermissionError, getattr(module, method))
                get_data.assert_not_called()
