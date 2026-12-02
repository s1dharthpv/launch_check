"""Demo data for the README screenshots. It is not used by the report or the tests.

`make_problems()` leaves the demo company with typical go-live problems, and `resolve()` fixes them
the way the report's hints describe. Run on a throwaway site only:

	bench --site your-site execute launch_check.tests.demo.make_problems
	bench --site your-site execute launch_check.tests.demo.resolve
"""

import frappe

from launch_check.tests.setup import COMPANY

TAX_ID = "DEMO-TAX-001"
OPENING_DATE = "2026-09-01"
ITEMS = ("LC Demo Widget", "LC Demo Bolt", "LC Demo Carton")
CUSTOMERS = ("LC Demo Traders", "LC Demo Traders Old")


def _leaf(doctype):
	return frappe.db.get_value(doctype, {"is_group": 0})


def _account(**filters):
	return frappe.db.get_value("Account", {"company": COMPANY, "is_group": 0, **filters})


def _opening_je(debit, credit, amount, submit=True):
	je = frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": OPENING_DATE,
			"voucher_type": "Opening Entry",
			"is_opening": "Yes",
			"accounts": [
				{"account": debit, "debit_in_account_currency": amount},
				{"account": credit, "credit_in_account_currency": amount},
			],
		}
	).insert()
	if submit:
		je.submit()
	return je


def _item(code, **extra):
	if frappe.db.exists("Item", code):
		return frappe.get_doc("Item", code)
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


def _bin(item_code, qty, rate):
	warehouse = frappe.db.get_value("Warehouse", {"company": COMPANY, "is_group": 0})
	frappe.get_doc(
		{
			"doctype": "Bin",
			"item_code": item_code,
			"warehouse": warehouse,
			"actual_qty": qty,
			"valuation_rate": rate,
		}
	).insert(ignore_permissions=True)


def make_problems():
	# Company setup: no round-off account.
	frappe.db.set_value("Company", COMPANY, "round_off_account", None)
	frappe.clear_document_cache("Company", COMPANY)
	# Opening balances: cash entered, the other side still sitting in Temporary Opening.
	_opening_je(_account(account_type="Cash"), _account(account_type="Temporary"), 250000)
	# Stock: one item without a rate, one below zero.
	_item(ITEMS[0])
	_bin(ITEMS[0], 40, 0)
	_item(ITEMS[1])
	_bin(ITEMS[1], -12, 5)
	# Masters: a sales UOM with no conversion, and two customers with one tax ID.
	carton = _item(ITEMS[2], sales_uom="Box")
	carton.set("uoms", [u for u in carton.uoms if u.uom == carton.stock_uom])
	carton.save()
	for name in CUSTOMERS:
		if frappe.db.exists("Customer", name):
			frappe.db.set_value("Customer", name, "disabled", 0)
			continue
		frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": name,
				"tax_id": TAX_ID,
				"customer_group": _leaf("Customer Group"),
				"territory": _leaf("Territory"),
			}
		).insert()
	# Documents: a test journal entry left in draft.
	cash, income = _account(account_type="Cash"), _account(root_type="Income")
	frappe.get_doc(
		{
			"doctype": "Journal Entry",
			"company": COMPANY,
			"posting_date": OPENING_DATE,
			"accounts": [
				{"account": cash, "debit_in_account_currency": 100},
				{"account": income, "credit_in_account_currency": 100},
			],
		}
	).insert()
	frappe.db.commit()  # nosemgrep


def resolve_blockers():
	round_off = _account(account_type="Round Off")
	frappe.db.set_value("Company", COMPANY, "round_off_account", round_off)
	frappe.clear_document_cache("Company", COMPANY)
	_opening_je(_account(account_type="Temporary"), _account(root_type="Equity"), 250000)
	frappe.db.commit()  # nosemgrep


def resolve():
	if not frappe.db.get_value("Company", COMPANY, "round_off_account"):
		resolve_blockers()
	for code in ITEMS[:2]:
		frappe.db.delete("Bin", {"item_code": code})
	frappe.db.set_value("Customer", CUSTOMERS[1], "disabled", 1)
	carton = frappe.get_doc("Item", ITEMS[2])
	carton.append("uoms", {"uom": "Box", "conversion_factor": 10})
	carton.save()
	for name in frappe.get_all("Journal Entry", {"company": COMPANY, "docstatus": 0}, pluck="name"):
		frappe.delete_doc("Journal Entry", name)
	frappe.db.commit()  # nosemgrep
