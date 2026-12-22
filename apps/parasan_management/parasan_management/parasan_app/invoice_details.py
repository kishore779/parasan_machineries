import frappe
from frappe.utils import flt
from india_compliance.gst_india.utils import get_gst_account_gst_tax_type_map

MACHINE_ITEMS = ("FG-MIX-100", "FG-CNV-030")


def stock_movements(invoice, item):
	"""Resolve the exact stock voucher row, including invoices made before delivery."""
	if invoice.update_stock:
		references = [("Sales Invoice", invoice.name, item.name)]
	elif item.dn_detail:
		delivery = frappe.db.get_value(
			"Delivery Note Item", item.dn_detail, ["parent", "item_code"], as_dict=True
		)
		references = (
			[("Delivery Note", delivery.parent, item.dn_detail)]
			if delivery
			and delivery.item_code == item.item_code
			and (not item.delivery_note or item.delivery_note == delivery.parent)
			else []
		)
	else:
		references = [
			("Delivery Note", row.parent, row.name)
			for row in frappe.get_all(
				"Delivery Note Item",
				filters={"si_detail": item.name, "item_code": item.item_code},
				fields=["parent", "name"],
			)
		]
	movements = []
	for doctype, voucher, detail in references:
		if doctype == "Delivery Note":
			delivery = frappe.db.get_value(
				doctype, voucher, ["docstatus", "company", "customer", "is_return"], as_dict=True
			)
			if (
				not delivery
				or delivery.docstatus != 1
				or delivery.company != invoice.company
				or delivery.customer != invoice.customer
				or bool(delivery.is_return) != bool(invoice.is_return)
			):
				continue
		movements.extend(
			frappe.get_all(
				"Stock Ledger Entry",
				filters={
					"voucher_type": doctype,
					"voucher_no": voucher,
					"voucher_detail_no": detail,
					"item_code": item.item_code,
					"company": invoice.company,
					"is_cancelled": 0,
				},
				fields=[
					"name",
					"serial_and_batch_bundle",
					"actual_qty",
					"stock_value_difference",
					"serial_no",
					"voucher_type",
					"voucher_detail_no",
				],
			)
		)
	if not movements and invoice.is_return and not invoice.update_stock:
		movements = linked_return_movements(invoice, item)
	return movements


def linked_return_movements(invoice, item):
	"""Resolve a single credit against its original invoice row and physical return."""
	if not invoice.return_against or not item.sales_invoice_item:
		return []
	original = frappe.get_doc("Sales Invoice", invoice.return_against)
	if (
		original.docstatus != 1
		or original.is_return
		or original.company != invoice.company
		or original.customer != invoice.customer
	):
		return []
	original_item = next((row for row in original.items if row.name == item.sales_invoice_item), None)
	if not original_item or original_item.item_code != item.item_code:
		return []
	credits = frappe.db.sql(
		"""
		select si_item.name from `tabSales Invoice Item` si_item
		join `tabSales Invoice` si on si.name = si_item.parent
		where si.docstatus = 1 and si.is_return = 1 and si.return_against = %s
		and si_item.sales_invoice_item = %s
	""",
		(original.name, original_item.name),
		pluck=True,
	)
	if credits != [item.name]:
		return []
	delivery_rows = [
		row.voucher_detail_no
		for row in stock_movements(original, original_item)
		if row.voucher_type == "Delivery Note"
	]
	if not delivery_rows:
		return []
	movements = frappe.db.sql(
		"""
		select sle.name, sle.serial_and_batch_bundle, sle.actual_qty, sle.stock_value_difference,
			sle.serial_no, sle.voucher_type, sle.voucher_detail_no
		from `tabDelivery Note Item` di
		join `tabDelivery Note` dn on dn.name = di.parent
		join `tabStock Ledger Entry` sle on sle.voucher_type = 'Delivery Note'
			and sle.voucher_no = dn.name and sle.voucher_detail_no = di.name
		where dn.docstatus = 1 and dn.is_return = 1 and dn.company = %s
			and dn.customer = %s and di.dn_detail in %s and sle.item_code = %s
			and sle.company = %s and sle.is_cancelled = 0 and sle.actual_qty > 0
	""",
		(invoice.company, invoice.customer, tuple(delivery_rows), item.item_code, invoice.company),
		as_dict=True,
	)
	if abs(sum(row.actual_qty for row in movements) - abs(flt(item.stock_qty))) > 0.000001:
		return []
	return movements


def serial_costs(invoice, item):
	"""Reconcile each bundle's historical serial values with its stock ledger entry."""
	result = {}
	for movement in stock_movements(invoice, item):
		entries = (
			frappe.get_all(
				"Serial and Batch Entry",
				filters={"parent": movement.serial_and_batch_bundle},
				fields=["serial_no", "qty", "stock_value_difference", "incoming_rate"],
				order_by="idx",
			)
			if movement.serial_and_batch_bundle
			else []
		)
		if not entries:
			for serial in (movement.serial_no or "").splitlines():
				if serial.strip():
					result[serial.strip()] = None
			continue
		valid = (
			all(
				row.serial_no and abs(flt(row.qty)) == 1 and row.stock_value_difference is not None
				for row in entries
			)
			and (movement.actual_qty > 0 if invoice.is_return else movement.actual_qty < 0)
			and abs(sum(flt(row.qty) for row in entries) - movement.actual_qty) < 0.000001
			and abs(sum(flt(row.stock_value_difference) for row in entries) - movement.stock_value_difference)
			<= 0.01
			and all(
				abs(flt(row.stock_value_difference) - flt(row.qty) * flt(row.incoming_rate)) <= 0.01
				for row in entries
			)
		)
		for row in entries:
			if row.serial_no:
				result[row.serial_no] = (
					-flt(row.stock_value_difference) if valid and row.serial_no not in result else None
				)
	return result


def invoice_serials(invoice, item):
	serials = list(serial_costs(invoice, item))
	if not serials and item.serial_and_batch_bundle:
		serials = frappe.get_all(
			"Serial and Batch Entry",
			filters={"parent": item.serial_and_batch_bundle, "serial_no": ["is", "set"]},
			pluck="serial_no",
			order_by="idx",
		)
	if not serials:
		serials = (item.get("serial_no") or "").splitlines()
	return list(dict.fromkeys(serial.strip() for serial in serials if serial.strip()))


def parasan_invoice_details(doc):
	# Print rendering already checks document access. Also enforce it if called as a helper.
	if not (doc.has_permission("read") or doc.has_permission("print")):
		frappe.throw("Sales Invoice permission required", frappe.PermissionError)
	serials = {
		row.name: invoice_serials(doc, row)
		for row in doc.items
		if row.item_code in MACHINE_ITEMS
		or row.serial_and_batch_bundle
		or row.get("serial_no")
		or frappe.get_cached_value("Item", row.item_code, "has_serial_no")
	}
	account_map = get_gst_account_gst_tax_type_map()
	taxes = []
	other_taxes = []
	for row in doc.taxes:
		kind = row.gst_tax_type or account_map.get(row.account_head)
		amount = flt(row.tax_amount_after_discount_amount)
		if kind in ("cgst", "sgst", "igst", "cess", "cess_non_advol"):
			rates = sorted(
				{flt(item.get(f"{kind}_rate")) for item in doc.items if item.get(f"{kind}_amount")}
			)
			rate = (
				", ".join(f"{value:g}%" for value in rates)
				if rates
				else (f"{flt(row.rate):g}%" if row.rate else "")
			)
			taxes.append({"label": kind.upper().replace("_", " "), "rate": rate, "amount": amount})
		elif amount:
			other_taxes.append({"label": row.description or row.account_head, "amount": amount})
	export = doc.gst_category == "Overseas" and doc.place_of_supply == "96-Other Countries"
	lut = export and not doc.is_export_with_gst
	has_gst = any(row["amount"] for row in taxes)
	return {
		"serials": serials,
		"taxes": taxes,
		"other_taxes": other_taxes,
		"total_gst": sum(row["amount"] for row in taxes),
		"taxable_amount": (
			sum(flt(item.taxable_value) for item in doc.items) / flt(doc.conversion_rate)
			if doc.conversion_rate and any(item.taxable_value for item in doc.items)
			else doc.net_total
		),
		"lut": lut and not has_gst,
		"inconsistent": (lut and has_gst) or (export and doc.is_export_with_gst and not has_gst),
	}
