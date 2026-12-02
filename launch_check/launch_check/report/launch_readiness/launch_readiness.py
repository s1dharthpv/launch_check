import frappe
from frappe import _
from frappe.query_builder.functions import Count, Sum
from frappe.utils import flt, formatdate, getdate, today

BLOCKER = "Blocker"
WARNING = "Warning"

# Doctypes whose drafts are listed in one row. Only those that carry a company are counted.
DRAFT_DOCTYPES = (
	"Sales Invoice",
	"Purchase Invoice",
	"Journal Entry",
	"Payment Entry",
	"Delivery Note",
	"Purchase Receipt",
	"Stock Entry",
)

# Company fields that ERPNext needs before it can post a sale, a purchase or an expense.
COMPANY_DEFAULTS = (
	"default_receivable_account",
	"default_payable_account",
	"default_income_account",
	"default_expense_account",
	"cost_center",
	"round_off_account",
	"round_off_cost_center",
)
# Only needed when the company uses perpetual inventory.
COMPANY_STOCK_DEFAULTS = ("stock_adjustment_account", "default_inventory_account")


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.company:
		frappe.throw(_("Company is required"))
	if not frappe.db.exists("Company", filters.company):
		frappe.throw(_("Company {0} does not exist").format(filters.company))
	on_date = getdate(filters.get("on_date") or today())
	company = filters.company

	rows = [
		check_fiscal_year(company, on_date),
		check_gl_balanced(company, on_date),
		check_temporary_opening(company, on_date),
		check_company_defaults(company),
		check_zero_valued_stock(company),
		check_negative_stock(company),
		check_duplicate_tax_ids("Customer"),
		check_duplicate_tax_ids("Supplier"),
		check_uom_conversions(),
		check_drafts(company),
	]
	rows = [r for r in rows if r]
	currency = frappe.get_cached_value("Company", company, "default_currency")
	for r in rows:
		r["currency"] = currency

	blockers = sum(1 for r in rows if r["status"] == BLOCKER)
	warnings = sum(1 for r in rows if r["status"] == WARNING)
	summary = [
		{
			"value": len(rows) - blockers - warnings,
			"label": _("Passed"),
			"datatype": "Int",
			"indicator": "Green",
		},
		{
			"value": warnings,
			"label": _("Warnings"),
			"datatype": "Int",
			"indicator": "Orange" if warnings else "Green",
		},
		{
			"value": blockers,
			"label": _("Blockers"),
			"datatype": "Int",
			"indicator": "Red" if blockers else "Green",
		},
	]
	return get_columns(), rows, None, None, summary


def get_columns():
	return [
		{"fieldname": "area", "label": _("Area"), "fieldtype": "Data", "width": 150, "align": "left"},
		{"fieldname": "check", "label": _("Check"), "fieldtype": "Data", "width": 400, "align": "left"},
		{"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100, "align": "left"},
		{"fieldname": "count", "label": _("Count"), "fieldtype": "Int", "width": 80},
		{
			"fieldname": "amount",
			"label": _("Amount"),
			"fieldtype": "Currency",
			"options": "currency",
			"width": 130,
		},
		{"fieldname": "hint", "label": _("What to do"), "fieldtype": "Data", "width": 800, "align": "left"},
	]


def _row(area, check, ok, severity, count=0, amount=0.0, hint=""):
	return {
		"area": area,
		"check": check,
		"status": "Pass" if ok else severity,
		"count": count,
		"amount": flt(amount),
		"hint": "" if ok else hint,
	}


def check_fiscal_year(company, on_date):
	fy = frappe.qb.DocType("Fiscal Year")
	fyc = frappe.qb.DocType("Fiscal Year Company")
	found = (
		frappe.qb.from_(fy)
		.left_join(fyc)
		.on(fyc.parent == fy.name)
		.select(fy.name, fyc.company)
		.where((fy.disabled == 0) & (fy.year_start_date <= on_date) & (fy.year_end_date >= on_date))
	).run()
	# A fiscal year with no company rows applies to every company.
	ok = any(co in (None, "", company) for _name, co in found)
	return _row(
		_("Opening balances"),
		_("A fiscal year covers the date and includes the company"),
		ok,
		BLOCKER,
		hint=_("Create a Fiscal Year that includes {0} and add {1} to it.").format(
			formatdate(on_date), company
		),
	)


def check_gl_balanced(company, on_date):
	gle = frappe.qb.DocType("GL Entry")
	diff = (
		frappe.qb.from_(gle)
		.select(Sum(gle.debit) - Sum(gle.credit))
		.where((gle.company == company) & (gle.is_cancelled == 0) & (gle.posting_date <= on_date))
	).run()[0][0]
	diff = flt(diff, 2)
	return _row(
		_("Opening balances"),
		_("General Ledger debits equal credits"),
		diff == 0,
		BLOCKER,
		amount=diff,
		hint=_("Debits and credits differ. Run the General Ledger and Trial Balance to find the voucher."),
	)


def check_temporary_opening(company, on_date):
	accounts = frappe.get_all(
		"Account",
		filters={"company": company, "account_type": "Temporary", "is_group": 0},
		pluck="name",
	)
	if not accounts:
		return None
	gle = frappe.qb.DocType("GL Entry")
	diff = (
		frappe.qb.from_(gle)
		.select(Sum(gle.debit) - Sum(gle.credit))
		.where(
			(gle.company == company)
			& (gle.is_cancelled == 0)
			& (gle.posting_date <= on_date)
			& (gle.account.isin(accounts))
		)
	).run()[0][0]
	diff = flt(diff, 2)
	return _row(
		_("Opening balances"),
		_("Temporary Opening account is zero"),
		diff == 0,
		BLOCKER,
		amount=diff,
		hint=_(
			"Opening balances are not complete: the Temporary Opening account should net to zero once "
			"every opening balance is entered. Enter the missing opening balances."
		),
	)


def check_company_defaults(company):
	company_doc = frappe.get_cached_doc("Company", company)
	fields = list(COMPANY_DEFAULTS)
	if company_doc.enable_perpetual_inventory:
		fields += list(COMPANY_STOCK_DEFAULTS)
	meta = frappe.get_meta("Company")
	missing = [_(meta.get_label(f)) for f in fields if not company_doc.get(f)]
	return _row(
		_("Company setup"),
		_("Company default accounts and cost center are set"),
		not missing,
		BLOCKER,
		count=len(missing),
		hint=_("Set these on the Company: {0}.").format(", ".join(missing)),
	)


def _company_bins(company):
	"""Bin rows for the warehouses of one company."""
	bin_ = frappe.qb.DocType("Bin")
	wh = frappe.qb.DocType("Warehouse")
	return (
		frappe.qb.from_(bin_)
		.join(wh)
		.on(wh.name == bin_.warehouse)
		.where(wh.company == company)
		.select(bin_.item_code, bin_.warehouse, bin_.actual_qty, bin_.valuation_rate)
	)


def check_zero_valued_stock(company):
	rows = _company_bins(company).run(as_dict=True)
	count = sum(1 for r in rows if flt(r.actual_qty) > 0 and flt(r.valuation_rate) == 0)
	return _row(
		_("Stock"),
		_("Stock on hand has a valuation rate"),
		count == 0,
		WARNING,
		count=count,
		hint=_(
			"These item and warehouse pairs have stock but a valuation rate of zero, so their stock value "
			"is zero. Fix the opening stock rate with a Stock Reconciliation."
		),
	)


def check_negative_stock(company):
	rows = _company_bins(company).run(as_dict=True)
	count = sum(1 for r in rows if flt(r.actual_qty) < 0)
	return _row(
		_("Stock"),
		_("No negative stock balances"),
		count == 0,
		WARNING,
		count=count,
		hint=_(
			"These item and warehouse pairs are below zero. Enter the missing receipts or opening stock. "
			"Check Allow Negative Stock in Stock Settings."
		),
	)


def check_duplicate_tax_ids(party_doctype):
	party = frappe.qb.DocType(party_doctype)
	dupes = (
		frappe.qb.from_(party)
		.select(party.tax_id, Count("*"))
		.where((party.disabled == 0) & party.tax_id.isnotnull() & (party.tax_id != ""))
		.groupby(party.tax_id)
		.having(Count("*") > 1)
	).run()
	count = len(dupes)
	return _row(
		_("Masters"),
		_("No two active {0} share a tax ID").format(_(party_doctype + "s")),
		count == 0,
		WARNING,
		count=count,
		hint=_(
			"{0} tax IDs appear on more than one active {1}. Merge or disable the duplicates before "
			"you start posting."
		).format(count, _(party_doctype)),
	)


def check_uom_conversions():
	# Items whose default purchase or sales UOM differs from the stock UOM need a conversion row.
	missing = frappe.db.sql(
		"""
		select item.name from `tabItem` item
		where item.disabled = 0 and (
			(ifnull(item.purchase_uom, '') != '' and item.purchase_uom != item.stock_uom
				and not exists (
					select 1 from `tabUOM Conversion Detail` d
					where d.parent = item.name and d.parenttype = 'Item' and d.uom = item.purchase_uom))
			or
			(ifnull(item.sales_uom, '') != '' and item.sales_uom != item.stock_uom
				and not exists (
					select 1 from `tabUOM Conversion Detail` d
					where d.parent = item.name and d.parenttype = 'Item' and d.uom = item.sales_uom))
		)
		""",
	)
	count = len(missing)
	return _row(
		_("Masters"),
		_("Purchase and sales UOMs have a conversion factor"),
		count == 0,
		WARNING,
		count=count,
		hint=_(
			"These items use a purchase or sales UOM that differs from the stock UOM but has no row in "
			"the item's UOM conversion table. Add the conversion factor."
		),
	)


def check_drafts(company):
	parts = []
	total = 0
	for doctype in DRAFT_DOCTYPES:
		if not frappe.get_meta(doctype).has_field("company"):
			continue
		n = frappe.db.count(doctype, {"docstatus": 0, "company": company})
		if n:
			total += n
			parts.append(f"{_(doctype)} {n}")
	return _row(
		_("Documents"),
		_("No draft transactions"),
		total == 0,
		WARNING,
		count=total,
		hint=_("Submit or delete these drafts, or leave them out if they are test data: {0}.").format(
			", ".join(parts)
		),
	)
