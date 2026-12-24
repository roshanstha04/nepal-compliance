import os
import unittest
from unittest.mock import MagicMock, patch

import frappe

from nepal_compliance import cbms_api, email_utils, private_files
from nepal_compliance.api import employee_benefit_claim


class TestAccessChecks(unittest.TestCase):
    def test_salary_based_amount_needs_hr_access(self):
        with patch.object(employee_benefit_claim.frappe, "db", MagicMock()) as db, patch.object(
            employee_benefit_claim.frappe, "has_permission", side_effect=frappe.PermissionError
        ), patch.object(employee_benefit_claim, "calculate_max_amount_eligible", return_value=60) as calculate:
            db.get_value.return_value = "someone.else@example.com"
            self.assertRaises(
                frappe.PermissionError, employee_benefit_claim.get_max_amount_eligible, "EMP-1", "2026-01-01"
            )
            calculate.assert_not_called()
            db.get_value.return_value = frappe.session.user
            self.assertEqual(employee_benefit_claim.get_max_amount_eligible("EMP-1", "2026-01-01"), 60)

    def test_invoice_email_needs_email_permission(self):
        doc = MagicMock()
        doc.check_permission.side_effect = frappe.PermissionError
        doc.has_permission.return_value = False
        with patch.object(email_utils.frappe, "get_doc", return_value=doc), patch.object(
            email_utils, "_send_invoice_email"
        ) as send:
            self.assertRaises(frappe.PermissionError, email_utils.send_invoice_email, "SINV-1", "Sales Invoice")
            self.assertFalse(email_utils.check_email_setup("Sales Invoice", "SINV-1"))
            send.assert_not_called()

    def test_cbms_resend_needs_submit_permission(self):
        doc = MagicMock()
        doc.check_permission.side_effect = frappe.PermissionError
        with patch.object(cbms_api.frappe, "get_doc", return_value=doc), patch.object(cbms_api, "enqueue") as enqueue:
            self.assertRaises(frappe.PermissionError, cbms_api.post_sales_invoice_or_return_to_cbms, "SINV-1")
            enqueue.assert_not_called()


class TestPrivateFiles(unittest.TestCase):
    def upload(self, doctype):
        # A document that isn't saved yet, as when a file is attached to a new form
        file = frappe.get_doc({
            "doctype": "File", "file_name": f"nc-test-{frappe.generate_hash(length=8)}.txt",
            "content": frappe.generate_hash(), "attached_to_doctype": doctype,
            "attached_to_name": "new-nc-test", "is_private": 0,
        })
        with patch("nepal_compliance.onboarding.on_change"):
            file.insert(ignore_permissions=True)
        self.addCleanup(self.remove, file)
        return file

    def remove(self, file):
        for folder in ("public", "private"):
            path = frappe.get_site_path(folder, "files", file.file_url.split("/")[-1])
            if os.path.exists(path):
                os.remove(path)
        frappe.db.delete("File", file.name)

    def test_public_upload_on_invoice_is_made_private(self):
        for doctype in private_files.PRIVATE_ATTACHMENT_DOCTYPES:
            with self.subTest(doctype=doctype):
                file = self.upload(doctype)
                private_files.make_upload_private(file)
                name = file.file_url.split("/")[-1]
                self.assertTrue(file.file_url.startswith("/private/files/"))
                self.assertEqual(frappe.db.get_value("File", file.name, "is_private"), 1)
                self.assertTrue(os.path.exists(frappe.get_site_path("private", "files", name)))
                self.assertFalse(os.path.exists(frappe.get_site_path("public", "files", name)))

    def test_other_uploads_stay_public(self):
        file = self.upload("Item")
        private_files.make_upload_private(file)
        self.assertTrue(file.file_url.startswith("/files/"))

    def test_private_attachment_cannot_be_made_public(self):
        file = self.upload("Sales Invoice")
        private_files.make_upload_private(file)
        file.is_private = 0
        self.assertRaises(frappe.ValidationError, private_files.prevent_making_public, file)
