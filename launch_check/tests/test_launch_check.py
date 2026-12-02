import frappe
from frappe.tests import IntegrationTestCase

from launch_check.launch_check.report.launch_readiness.launch_readiness import execute
from launch_check.tests.setup import COMPANY

GO_LIVE = "2026-10-01"
STATUSES = {"Pass", "Warning", "Blocker"}


def _run(**extra):
	_cols, rows, _msg, _chart, summary = execute({"company": COMPANY, "on_date": GO_LIVE, **extra})
	return rows, summary


def _row(rows, start):
	return next(r for r in rows if r["check"].startswith(start))


def _je(accounts, opening=False):
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": "2026-09-01",
			"voucher_type": "Opening Entry" if opening else "Journal Entry",
			"is_opening": "Yes" if opening else "No",
			"accounts": accounts,
		}
	)
	je.insert()
	return je


def _leaf(doctype):
	return frappe.db.get_value(doctype, {"is_group": 0})


def _account(**filters):
	return frappe.db.get_value("Account", {"company": COMPANY, "is_group": 0, **filters})


class TestLaunchCheck(IntegrationTestCase):
	def setUp(self):
		# Everything a test creates is rolled back, and the cached Company is dropped afterwards.
		self.addCleanup(frappe.clear_document_cache, "Company", COMPANY)
		self.addCleanup(frappe.db.rollback)

	def test_rows_have_the_expected_shape(self):
		rows, summary = _run()
		self.assertTrue(rows)
		for r in rows:
			self.assertIn(r["status"], STATUSES)
			for key in ("area", "check", "count", "amount", "hint", "currency"):
				self.assertIn(key, r)
			# A passing check shows no hint.
			if r["status"] == "Pass":
				self.assertEqual(r["hint"], "")
		self.assertEqual(sum(s["value"] for s in summary), len(rows))

	def test_clean_company_has_no_blockers(self):
		rows, summary = _run()
		blockers = [r["check"] for r in rows if r["status"] == "Blocker"]
		self.assertEqual(blockers, [])
		self.assertEqual(next(s for s in summary if s["label"] == "Blockers")["value"], 0)

	def test_fiscal_year_must_cover_the_date(self):
		self.assertEqual(_row(_run()[0], "A fiscal year")["status"], "Pass")
		rows, _summary = _run(on_date="2035-06-01")
		self.assertEqual(_row(rows, "A fiscal year")["status"], "Blocker")

	def test_general_ledger_balanced(self):
		self.assertEqual(_row(_run()[0], "General Ledger")["status"], "Pass")

	def test_temporary_opening_must_net_to_zero(self):
		temp = _account(account_type="Temporary")
		cash = _account(account_type="Cash")
		equity = _account(root_type="Equity")
		self.assertTrue(temp and cash and equity)
		first = _je(
			[
				{"account": cash, "debit_in_account_currency": 1000},
				{"account": temp, "credit_in_account_currency": 1000},
			],
			opening=True,
		)
		first.submit()
		row = _row(_run()[0], "Temporary Opening")
		self.assertEqual(row["status"], "Blocker")
		self.assertEqual(row["amount"], -1000)
		second = _je(
			[
				{"account": temp, "debit_in_account_currency": 1000},
				{"account": equity, "credit_in_account_currency": 1000},
			],
			opening=True,
		)
		second.submit()
		self.assertEqual(_row(_run()[0], "Temporary Opening")["status"], "Pass")

	def test_company_defaults_missing_is_named_in_the_hint(self):
		frappe.db.set_value("Company", COMPANY, "round_off_account", None)
		frappe.clear_document_cache("Company", COMPANY)
		row = _row(_run()[0], "Company default")
		self.assertEqual(row["status"], "Blocker")
		self.assertEqual(row["count"], 1)
		self.assertIn("Round Off Account", row["hint"])

	def _item(self, code, **extra):
		return frappe.get_doc(
			{
				"doctype": "Item",
				"item_code": code,
				"item_name": code,
				"item_group": "All Item Groups",
				"stock_uom": "Nos",
				"is_stock_item": 1,
				**extra,
			}
		).insert()

	def _bin(self, item_code, qty, rate):
		warehouse = frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0})
		return frappe.get_doc(
			{
				"doctype": "Bin",
				"item_code": item_code,
				"warehouse": warehouse,
				"actual_qty": qty,
				"valuation_rate": rate,
			}
		).insert(ignore_permissions=True)

	def test_zero_valued_stock(self):
		self._item("LC Zero Value")
		self._bin("LC Zero Value", 10, 0)
		row = _row(_run()[0], "Stock on hand")
		self.assertEqual(row["status"], "Warning")
		self.assertEqual(row["count"], 1)

	def test_valued_stock_passes(self):
		self._item("LC Valued")
		self._bin("LC Valued", 10, 25)
		self.assertEqual(_row(_run()[0], "Stock on hand")["status"], "Pass")

	def test_negative_stock(self):
		self._item("LC Negative")
		self._bin("LC Negative", -5, 10)
		row = _row(_run()[0], "No negative stock")
		self.assertEqual(row["status"], "Warning")
		self.assertEqual(row["count"], 1)

	def _party(self, doctype, name, tax_id, **extra):
		return frappe.get_doc(
			{"doctype": doctype, f"{doctype.lower()}_name": name, "tax_id": tax_id, **extra}
		).insert()

	def test_duplicate_customer_tax_ids(self):
		for name in ("LC Customer A", "LC Customer B"):
			self._party(
				"Customer",
				name,
				"LCTAX0001",
				customer_group=_leaf("Customer Group"),
				territory=_leaf("Territory"),
			)
		row = _row(_run()[0], "No two active Customers")
		self.assertEqual(row["status"], "Warning")
		self.assertEqual(row["count"], 1)

	def test_duplicate_supplier_tax_ids(self):
		for name in ("LC Supplier A", "LC Supplier B"):
			self._party("Supplier", name, "LCTAX0002", supplier_group=_leaf("Supplier Group"))
		row = _row(_run()[0], "No two active Suppliers")
		self.assertEqual(row["status"], "Warning")
		self.assertEqual(row["count"], 1)

	def test_distinct_tax_ids_pass(self):
		self._party(
			"Customer",
			"LC Customer C",
			"LCTAX0003",
			customer_group=_leaf("Customer Group"),
			territory=_leaf("Territory"),
		)
		self._party(
			"Customer",
			"LC Customer D",
			"LCTAX0004",
			customer_group=_leaf("Customer Group"),
			territory=_leaf("Territory"),
		)
		self.assertEqual(_row(_run()[0], "No two active Customers")["status"], "Pass")

	def test_uom_conversion_missing_then_present(self):
		item = self._item("LC Boxed", sales_uom="Box")
		self.assertEqual(_row(_run()[0], "Purchase and sales")["status"], "Warning")
		item.append("uoms", {"uom": "Box", "conversion_factor": 10})
		item.save()
		self.assertEqual(_row(_run()[0], "Purchase and sales")["status"], "Pass")

	def test_draft_documents_are_listed_by_type(self):
		cash = _account(account_type="Cash")
		income = _account(root_type="Income")
		_je(
			[
				{"account": cash, "debit_in_account_currency": 10},
				{"account": income, "credit_in_account_currency": 10},
			]
		)
		row = _row(_run()[0], "No draft")
		self.assertEqual(row["status"], "Warning")
		self.assertGreaterEqual(row["count"], 1)
		self.assertIn("Journal Entry", row["hint"])

	def test_report_is_read_only(self):
		doctypes = ("GL Entry", "Journal Entry", "Item", "Bin", "Customer", "Supplier", "Company")
		before = {d: frappe.db.count(d) for d in doctypes}
		_run()
		self.assertEqual(before, {d: frappe.db.count(d) for d in doctypes})

	def test_company_is_required(self):
		with self.assertRaises(frappe.ValidationError):
			execute({"on_date": GO_LIVE})
