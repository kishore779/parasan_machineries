import frappe
from frappe import _
from frappe.utils import flt, getdate

from parasan_management.parasan_app.invoice_details import (
	MACHINE_ITEMS,
	invoice_serials,
	serial_costs,
	stock_movements,
)


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.from_date or not filters.to_date or getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("Select a valid From Date and To Date."))
	if filters.machine and filters.machine not in MACHINE_ITEMS:
		frappe.throw(_("Select a supported machine item."))
	criteria = {"docstatus": 1, "posting_date": ["between", [filters.from_date, filters.to_date]]}
	if filters.customer:
		criteria["customer"] = filters.customer
	if filters.company:
		criteria["company"] = filters.company
	invoices = frappe.get_list(
		"Sales Invoice", filters=criteria, pluck="name", limit_page_length=0, order_by="posting_date, name"
	)
	columns = [
		column("invoice_or_item", "Sales Invoice / Item", "Data", width=260),
		column("serial_no", "Machine Serial Number", "Link", "Serial No", 170),
		column("item_code", "Item Code", "Link", "Item"),
		column("customer", "Customer", "Link", "Customer", 180),
		column("posting_date", "Invoice Date", "Date"),
		column("selling_price", "Selling Price (INR)", "Currency", "INR"),
		column("actual_cost", "Actual Machine Cost", "Currency", "INR"),
		column("profit", "Profit", "Currency", "INR"),
		column("profit_percentage", "Profit Percentage", "Percent"),
		column("status", "Valuation / Return Status", "Data", width=300),
	]
	data = []
	machine_data = []
	for name in invoices:
		invoice = frappe.get_doc("Sales Invoice", name)
		if frappe.get_cached_value("Company", invoice.company, "default_currency") != "INR":
			continue
		invoice_rows = []
		for item in invoice.items:
			if item.item_code not in MACHINE_ITEMS or (filters.machine and item.item_code != filters.machine):
				continue
			invoice_rows.extend(machine_rows(invoice, item))
		if not invoice_rows:
			continue

		# Only machine rows contribute to profit; the parent summarizes the invoice.
		selling = sum(row["selling_price"] for row in invoice_rows)
		complete = all(row["actual_cost"] is not None for row in invoice_rows)
		cost = sum(row["actual_cost"] for row in invoice_rows) if complete else None
		profit = flt(selling - cost, 2) if complete else None
		data.append(dict(
			invoice_or_item=invoice.name, invoice=invoice.name, indent=0,
			customer=invoice.customer, posting_date=invoice.posting_date,
			selling_price=selling, actual_cost=cost, profit=profit,
			profit_percentage=flt(profit / selling * 100, 2) if complete and selling else None,
		))
		data.extend(invoice_rows)
		machine_data.extend(invoice_rows)

		# Show other sold item names for context without including them in machine profit.
		machine_codes = {row["item_code"] for row in invoice_rows}
		for item in invoice.items:
			if item.item_code not in machine_codes:
				data.append(dict(
					invoice_or_item=item.item_name or item.item_code,
					item_code=item.item_code, invoice=invoice.name, indent=1,
				))
	complete = all(row["actual_cost"] is not None for row in machine_data)
	selling = sum(row["selling_price"] for row in machine_data)
	cost = sum(row["actual_cost"] or 0 for row in machine_data) if complete else None
	profit = flt(selling - cost, 2) if complete else None
	summary = [
		{"label": _("Total Selling Price"), "value": selling, "datatype": "Currency", "currency": "INR"},
		{
			"label": _("Total Actual Machine Cost"),
			"value": cost if complete else _("Unresolved"),
			"datatype": "Currency" if complete else "Data",
			"currency": "INR",
		},
		{
			"label": _("Total Profit"),
			"value": profit if complete else _("Unresolved"),
			"datatype": "Currency" if complete else "Data",
			"currency": "INR",
		},
		{
			"label": _("Overall Profit Percentage"),
			"value": flt(profit / selling * 100, 2)
			if complete and selling
			else (0 if complete else _("Unresolved")),
			"datatype": "Percent" if complete else "Data",
		},
	]
	return columns, data, None, None, summary


def machine_rows(invoice, item):
	costs = serial_costs(invoice, item)
	qty = abs(flt(item.stock_qty))
	base = dict(
		item_code=item.item_code,
		customer=invoice.customer,
		invoice=invoice.name,
		invoice_or_item=item.item_name or item.item_code,
		indent=1,
		posting_date=invoice.posting_date,
	)
	# Preserve identifiable serial rows even when the quantity or cost is incomplete.
	if not costs:
		costs = dict.fromkeys(invoice_serials(invoice, item))
	if invoice.is_return and not costs and item.sales_invoice_item and invoice.return_against:
		original = frappe.get_doc("Sales Invoice", invoice.return_against)
		original_item = next((row for row in original.items if row.name == item.sales_invoice_item), None)
		if original_item and original.company == invoice.company and original.customer == invoice.customer:
			original_costs = serial_costs(original, original_item)
			if len(original_costs) == qty:
				# A credit without an exact stock return reference has unresolved cost.
				costs = dict.fromkeys(original_costs)
	if not qty or len(costs) > qty:
		return [
			dict(
				base,
				serial_no=None,
				selling_price=flt(item.base_net_amount, 2),
				actual_cost=None,
				profit=None,
				profit_percentage=None,
				status=_("Serial quantity or stock reference unresolved"),
			)
		]
	if len(costs) < qty:
		costs[None] = None

	rows = []
	allocated = 0
	for index, (serial, cost) in enumerate(costs.items()):
		selling = (
			flt(item.base_net_amount / qty, 2)
			if index < len(costs) - 1
			else flt(item.base_net_amount - allocated, 2)
		)
		allocated += selling
		status = _("Sales return") if invoice.is_return else _("Reconciled")
		if cost is None:
			status = _("Historical serial valuation unresolved")
		elif not invoice.is_return and returned_without_credit(invoice, item, serial):
			cost = None
			status = _("Returned stock; credit invoice not identified")
		profit = flt(selling - cost, 2) if cost is not None else None
		rows.append(
			dict(
				base,
				serial_no=serial,
				selling_price=selling,
				actual_cost=cost,
				profit=profit,
				profit_percentage=flt(profit / selling * 100, 2)
				if profit is not None and selling
				else (0 if profit is not None else None),
				status=status,
			)
		)
	return rows


def returned_without_credit(invoice, item, serial):
	# A physical return without a matching submitted credit invoice must be flagged.
	details = [
		movement.voucher_detail_no
		for movement in stock_movements(invoice, item)
		if movement.voucher_type == "Delivery Note"
	]
	if not details:
		return False
	returns = frappe.db.sql(
		"""
		select distinct dn.name
		from `tabDelivery Note` dn
		join `tabDelivery Note Item` di on di.parent = dn.name
		join `tabStock Ledger Entry` sle on sle.voucher_type = 'Delivery Note'
			and sle.voucher_no = dn.name and sle.voucher_detail_no = di.name and sle.is_cancelled = 0
		join `tabSerial and Batch Entry` se on se.parent = sle.serial_and_batch_bundle
		where dn.docstatus = 1 and dn.is_return = 1 and dn.company = %s
			and se.serial_no = %s and di.dn_detail in %s
	""",
		(invoice.company, serial, tuple(details)),
		pluck=True,
	)
	if not returns:
		return False
	for credit in frappe.get_all(
		"Sales Invoice",
		filters={"docstatus": 1, "is_return": 1, "return_against": invoice.name},
		pluck="name",
	):
		doc = frappe.get_doc("Sales Invoice", credit)
		if any(serial in serial_costs(doc, item) for item in doc.items if item.item_code in MACHINE_ITEMS):
			return False
	return True


def column(fieldname, label, fieldtype, options=None, width=140):
	return dict(fieldname=fieldname, label=_(label), fieldtype=fieldtype, options=options, width=width)
