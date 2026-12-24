import unittest
from unittest.mock import MagicMock, patch

import frappe

from nepal_compliance import customer_tds


class FakePaymentEntry(frappe._dict):
    def get_doc_before_save(self):
        return self.get("_before")

    def precision(self, fieldname, parentfield=None):
        return 2

    def set(self, key, value):
        self[key] = value

    def append(self, key, value):
        self.setdefault(key, []).append(frappe._dict(value))


def ref(name, outstanding, allocated=0):
    return frappe._dict(
        reference_doctype="Sales Invoice", reference_name=name, outstanding_amount=outstanding, allocated_amount=allocated
    )


def payment(paid, references, deductions=None, apply=1, write_off=0):
    return FakePaymentEntry(
        name="PE-1",
        company="ACME",
        cost_center="Main - A",
        payment_type="Receive",
        party_type="Customer",
        paid_amount=paid,
        apply_customer_tds=apply,
        write_off_short_payment=write_off,
        tds_receivable_account="TDS Receivable - A",
        references=references,
        deductions=deductions or [],
    )


class TestAllocateWithTds(unittest.TestCase):
    def test_full_payment_settles_invoice(self):
        rows = [ref("SINV-1", 113000)]
        self.assertEqual(customer_tds.allocate_with_tds(rows, 111500, {"SINV-1": 1500}), [(113000, 1500)])

    def test_partial_payment_books_full_tds(self):
        rows = [ref("SINV-1", 113000)]
        self.assertEqual(customer_tds.allocate_with_tds(rows, 50000, {"SINV-1": 1500}), [(51500, 1500)])

    def test_fifo_across_invoices(self):
        rows = [ref("SINV-1", 11300), ref("SINV-2", 22600)]
        result = customer_tds.allocate_with_tds(rows, 20000, {"SINV-1": 150, "SINV-2": 300})
        self.assertEqual(result, [(11300, 150), (9150, 300)])

    def test_invoice_without_cash_gets_no_tds(self):
        rows = [ref("SINV-1", 11300), ref("SINV-2", 22600)]
        result = customer_tds.allocate_with_tds(rows, 11150, {"SINV-1": 150, "SINV-2": 300})
        self.assertEqual(result, [(11300, 150), (0.0, 0.0)])


class TestAllocateCashWithTds(unittest.TestCase):
    def allocate(self, outstanding, cash, tds=1500):
        return customer_tds.allocate_cash_with_tds([ref("SINV-1", outstanding)], {"SINV-1": cash}, {"SINV-1": tds})

    def test_net_payment_settles_invoice(self):
        self.assertEqual(self.allocate(113000, 111500), [(113000, 1500)])

    def test_partial_payment_books_full_tds(self):
        self.assertEqual(self.allocate(113000, 50000), [(51500, 1500)])

    def test_full_payment_holds_no_tds(self):
        self.assertEqual(self.allocate(113000, 113000), [(113000, 0)])

    def test_invoice_without_cash_gets_no_tds(self):
        self.assertEqual(self.allocate(113000, 0), [(0, 0)])

    def test_fraction_of_a_paisa_does_not_stay_open(self):
        rows = [ref("SINV-1", 189000)]
        result = customer_tds.allocate_cash_with_tds(rows, {"SINV-1": 186491.15}, {"SINV-1": 2508.8496}, 4)
        self.assertEqual(result, [(189000, 2508.85)])

    def test_payment_terms_share_the_cash_and_one_tds(self):
        rows = [ref("SINV-1", 40000), ref("SINV-1", 73000)]
        for cash, expected in ((111500, [(40000, 1500), (73000, 0)]), (50000, [(40000, 1500), (11500, 0)]), (113000, [(40000, 0), (73000, 0)])):
            with self.subTest(cash=cash):
                self.assertEqual(customer_tds.allocate_cash_with_tds(rows, {"SINV-1": cash}, {"SINV-1": 1500}), expected)


class TestOpenRows(unittest.TestCase):
    def test_payment_term_rows_use_the_schedule(self):
        rows = [ref("SINV-1", 100000), ref("SINV-1", 100000), ref("SINV-2", 500)]
        rows[0].payment_term, rows[1].payment_term = "60%", "40%"
        invoice = frappe._dict(
            name="SINV-1", outstanding_amount=100000, currency="NPR", party_account_currency="NPR", conversion_rate=1
        )
        schedule = [
            frappe._dict(parent="SINV-1", payment_term="60%", outstanding=67800),
            frappe._dict(parent="SINV-1", payment_term="40%", outstanding=45200),
        ]
        with patch("nepal_compliance.customer_tds.frappe.get_all", side_effect=[[invoice], schedule]):
            result = customer_tds._open_rows(rows)
        # the invoice's own outstanding caps the terms
        self.assertEqual([r.outstanding_amount for r in result], [67800, 32200, 500])


class TestCustomerTdsSettings(unittest.TestCase):
    @patch("nepal_compliance.customer_tds.frappe.get_cached_doc")
    def test_empty_rate_falls_back_to_default(self, get_cached_doc):
        row = frappe._dict(company="ACME", tds_receivable_account="TDS Receivable - A")
        get_cached_doc.return_value = frappe._dict(customer_tds_rate=0.0, vat_accounts=[row])
        self.assertEqual(customer_tds._customer_tds_settings("ACME"), (1.5, "TDS Receivable - A"))


@patch("nepal_compliance.customer_tds._tds_by_invoice")
class TestApplyCustomerTds(unittest.TestCase):
    def test_adds_deduction_and_raises_allocation(self, tds_by_invoice):
        tds_by_invoice.return_value = {"SINV-1": (1500, 1)}
        doc = payment(50000, [ref("SINV-1", 113000, 50000)])
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.references[0].allocated_amount, 51500)
        self.assertEqual(doc.references[0].customer_tds_amount, 1500)
        self.assertEqual([(d.account, d.amount) for d in doc.deductions], [("TDS Receivable - A", 1500)])
        self.assertEqual(doc.customer_tds_amount, 1500)

    def test_second_receipt_books_no_tds(self, tds_by_invoice):
        tds_by_invoice.return_value = {}
        doc = payment(61500, [ref("SINV-1", 61500, 61500)])
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.references[0].allocated_amount, 61500)
        self.assertEqual(doc.deductions, [])

    def test_write_off_row_counts_towards_settlement(self, tds_by_invoice):
        tds_by_invoice.return_value = {"SINV-1": (1500.41, 1)}
        write_off = frappe._dict(account="Write Off - A", amount=0.10)
        doc = payment(111530, [ref("SINV-1", 113030.51)], [write_off])
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.references[0].allocated_amount, 113030.51)
        self.assertEqual([d.account for d in doc.deductions], ["Write Off - A", "TDS Receivable - A"])

    def test_running_twice_keeps_one_tds_row(self, tds_by_invoice):
        tds_by_invoice.return_value = {"SINV-1": (1500, 1)}
        doc = payment(111500, [ref("SINV-1", 113000)])
        customer_tds.apply_customer_tds(doc)
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(len(doc.deductions), 1)
        self.assertEqual(doc.references[0].allocated_amount, 113000)

    def test_unticking_removes_tds_and_reallocates_cash(self, tds_by_invoice):
        tds_by_invoice.return_value = {"SINV-1": (1500, 1)}
        doc = payment(50000, [ref("SINV-1", 113000)])
        customer_tds.apply_customer_tds(doc)
        doc.apply_customer_tds = 0
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.deductions, [])
        self.assertEqual(doc.references[0].allocated_amount, 50000)
        self.assertEqual(doc.customer_tds_amount, 0)

    def test_ignores_supplier_payments(self, tds_by_invoice):
        doc = payment(50000, [ref("SINV-1", 113000, 50000)])
        doc.party_type = "Supplier"
        customer_tds.apply_customer_tds(doc)
        tds_by_invoice.assert_not_called()
        self.assertEqual(doc.references[0].allocated_amount, 50000)


COMPANY_DEFAULTS = frappe._dict(
    write_off_account="Write Off - A", write_off_cost_center=None, cost_center="Main - A", default_currency="NPR"
)


@patch("nepal_compliance.customer_tds.frappe.get_cached_doc", return_value=frappe._dict(max_short_payment_write_off=0))
@patch("nepal_compliance.customer_tds.frappe.get_cached_value", return_value=COMPANY_DEFAULTS)
@patch("nepal_compliance.customer_tds._tds_by_invoice")
class TestWriteOffShortPayment(unittest.TestCase):
    def test_short_cash_is_written_off_and_invoice_settled(self, tds_by_invoice, _company, settings):
        tds_by_invoice.return_value = {"SINV-1": (1500, 1)}
        doc = payment(111000, [ref("SINV-1", 113000, 111000)], write_off=1)
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.references[0].allocated_amount, 113000)
        self.assertEqual(
            [(d.account, d.amount) for d in doc.deductions], [("TDS Receivable - A", 1500), ("Write Off - A", 500)]
        )
        self.assertEqual(doc.deductions[1].is_short_payment_write_off, 1)

    def test_works_without_customer_tds(self, tds_by_invoice, _company, settings):
        doc = payment(27200, [ref("SINV-1", 27545, 27200)], apply=0, write_off=1)
        customer_tds.apply_customer_tds(doc)
        tds_by_invoice.assert_not_called()
        self.assertEqual(doc.references[0].allocated_amount, 27545)
        self.assertEqual([(d.account, d.amount) for d in doc.deductions], [("Write Off - A", 345)])

    def test_changing_paid_amount_replaces_the_write_off_row(self, tds_by_invoice, _company, settings):
        doc = payment(27200, [ref("SINV-1", 27545)], apply=0, write_off=1)
        customer_tds.apply_customer_tds(doc)
        doc.paid_amount = 27500
        customer_tds.apply_customer_tds(doc)
        self.assertEqual([(d.account, d.amount) for d in doc.deductions], [("Write Off - A", 45)])
        self.assertEqual(doc.references[0].allocated_amount, 27545)

    def test_nothing_written_off_when_paid_in_full(self, tds_by_invoice, _company, settings):
        tds_by_invoice.return_value = {"SINV-1": (1500, 1)}
        doc = payment(111500, [ref("SINV-1", 113000)], write_off=1)
        customer_tds.apply_customer_tds(doc)
        self.assertEqual([d.account for d in doc.deductions], ["TDS Receivable - A"])

    def test_unticking_removes_the_write_off(self, tds_by_invoice, _company, settings):
        doc = payment(27200, [ref("SINV-1", 27545)], apply=0, write_off=1)
        customer_tds.apply_customer_tds(doc)
        doc.write_off_short_payment = 0
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.deductions, [])
        self.assertEqual(doc.references[0].allocated_amount, 27200)


    def test_uses_the_selected_account(self, tds_by_invoice, _company, settings):
        doc = payment(27200, [ref("SINV-1", 27545)], apply=0, write_off=1)
        doc.short_payment_write_off_account = "Discount Allowed - A"
        customer_tds.apply_customer_tds(doc)
        self.assertEqual([(d.account, d.amount) for d in doc.deductions], [("Discount Allowed - A", 345)])

    def test_defaults_to_the_company_write_off_account(self, tds_by_invoice, _company, settings):
        doc = payment(27545, [ref("SINV-1", 27545)], apply=0, write_off=1)
        customer_tds.apply_customer_tds(doc)
        self.assertEqual(doc.short_payment_write_off_account, "Write Off - A")
        self.assertEqual(doc.deductions, [])

    @patch("nepal_compliance.customer_tds.fmt_money", side_effect=lambda amount, currency=None: str(amount))
    def test_write_off_above_the_maximum_is_refused(self, _fmt, tds_by_invoice, _company, settings):
        settings.return_value = frappe._dict(max_short_payment_write_off=100)
        doc = payment(27200, [ref("SINV-1", 27545)], apply=0, write_off=1)
        with self.assertRaises(frappe.ValidationError):
            customer_tds.apply_customer_tds(doc)

    def test_write_off_up_to_the_maximum_is_allowed(self, tds_by_invoice, _company, settings):
        settings.return_value = frappe._dict(max_short_payment_write_off=345)
        doc = payment(27200, [ref("SINV-1", 27545)], apply=0, write_off=1)
        customer_tds.apply_customer_tds(doc)
        self.assertEqual([d.amount for d in doc.deductions], [345])

    def test_short_payment_without_any_account_is_refused(self, tds_by_invoice, _company, settings):
        _company.return_value = frappe._dict(COMPANY_DEFAULTS, write_off_account=None)
        doc = payment(27200, [ref("SINV-1", 27545)], apply=0, write_off=1)
        with self.assertRaises(frappe.ValidationError):
            customer_tds.apply_customer_tds(doc)

class TestBookTdsOnSalesInvoice(unittest.TestCase):
    def test_full_tds_goes_against_an_open_invoice(self):
        rows = customer_tds.tds_party_rows(1500, 113000, "SINV-1")
        self.assertEqual([(r["credit_in_account_currency"], r.get("reference_name")) for r in rows], [(1500, "SINV-1")])

    def test_tds_above_outstanding_stays_as_advance(self):
        rows = customer_tds.tds_party_rows(1500, 1000, "SINV-1")
        self.assertEqual([r["credit_in_account_currency"] for r in rows], [1000, 500])
        self.assertEqual(rows[1]["is_advance"], "Yes")
        self.assertNotIn("reference_name", rows[1])

    def test_less_than_a_paisa_open_is_not_settled(self):
        rows = customer_tds.tds_party_rows(1500, 0.0088, "SINV-1")
        self.assertEqual([(r["credit_in_account_currency"], r.get("reference_name")) for r in rows], [(1500, None)])

    def test_fully_paid_invoice_gets_only_an_advance(self):
        rows = customer_tds.tds_party_rows(1500, 0, "SINV-1")
        self.assertEqual([r["credit_in_account_currency"] for r in rows], [1500])

    def test_credit_note_debits_the_customer(self):
        rows = customer_tds.tds_party_rows(1500, -113000, "SRET-1", is_return=True)
        self.assertEqual(rows[0]["debit_in_account_currency"], 1500)

    @patch("nepal_compliance.customer_tds._booked_on_receipt", return_value=None)
    @patch("nepal_compliance.customer_tds.frappe.db", new_callable=MagicMock)
    def test_only_customers_set_to_sales_invoice(self, db, _receipt):
        invoice = frappe._dict(name="SINV-1", customer="C", is_opening="No")
        cases = ((1, "On Sales Invoice", True), (1, "On Receipt", False), (1, None, False), (0, "On Sales Invoice", False))
        for deducts, booking, expected in cases:
            db.get_value.return_value = frappe._dict(deduct_tds_on_receipt=deducts, customer_tds_booking=booking)
            self.assertEqual(customer_tds._should_book_with_invoice(invoice), expected)
        db.get_value.return_value = frappe._dict(deduct_tds_on_receipt=1, customer_tds_booking="On Sales Invoice")
        for flag in ({"receive_without_tds": 1}, {"is_opening": "Yes"}, {"is_pos": 1}):
            self.assertFalse(customer_tds._should_book_with_invoice(frappe._dict(invoice, **flag)))


if __name__ == "__main__":
    unittest.main()
