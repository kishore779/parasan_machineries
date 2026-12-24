import frappe
from frappe import _
from frappe.utils import add_days, date_diff, flt, getdate, today
from india_compliance.gst_india.utils import get_gst_account_gst_tax_type_map

from parasan_management.parasan_app.report.machine_profit.machine_profit import column


def execute(filters=None):
	filters = frappe._dict(filters or {})
	if not filters.from_date or not filters.to_date or getdate(filters.from_date) > getdate(filters.to_date):
		frappe.throw(_("Select a valid From Date and To Date."))
	as_of = getdate(filters.as_of_date or today())
	criteria = {
		"docstatus": 1,
		"is_reverse_charge": 1,
		"posting_date": ["between", [filters.from_date, min(getdate(filters.to_date), as_of)]],
	}
	if filters.supplier:
		criteria["supplier"] = filters.supplier
	if filters.company:
		criteria["company"] = filters.company
	columns = [
		column("supplier", "Supplier", "Link", "Supplier", 180),
		column("supplier_gstin", "Supplier GSTIN", "Data", width=160),
		column("invoice", "Purchase Invoice", "Link", "Purchase Invoice", 180),
		column("created_by", "Created By", "Data", width=220),
		column("bill_no", "Supplier Bill Number", "Data"),
		column("self_invoice_number", "Self Invoice Number", "Data"),
		column("receipt_date", "Date of Receipt", "Date"),
		column("cgst", "CGST", "Currency", "currency"),
		column("sgst", "SGST", "Currency", "currency"),
		column("igst", "IGST", "Currency", "currency"),
		column("total_rcm_tax", "Total RCM Tax", "Currency", "currency"),
		column("due_date", "Self Invoice Due Date", "Date"),
		column("days_remaining", "Days Remaining", "Int"),
		column("irn", "IRN", "Data", width=240),
		column("status", "Self Invoice Status", "Data", width=270),
		column("currency", "Company Currency", "Link", "Currency"),
		column("tax_status", "Tax Classification", "Data", width=240),
	]
	account_map = get_gst_account_gst_tax_type_map()
	data = []
	for name in frappe.get_list(
		"Purchase Invoice", filters=criteria, pluck="name", limit_page_length=0, order_by="posting_date, name"
	):
		doc = frappe.get_doc("Purchase Invoice", name)
		row = dict(
			supplier=doc.supplier,
			supplier_gstin=doc.supplier_gstin,
			invoice=doc.name,
			created_by=frappe.get_cached_value("User", doc.owner, "email") or doc.owner,
			bill_no=doc.bill_no,
			irn=doc.get("irn") or doc.get("custom_rcm_irn"),
			currency=frappe.get_cached_value("Company", doc.company, "default_currency"),
		)
		row.update(rcm_tax(doc, account_map))
		row.update(compliance(doc, as_of))
		data.append(row)
	summary = []
	for currency in sorted({row["currency"] for row in data}):
		for key, label in [
			("cgst", "CGST"),
			("sgst", "SGST"),
			("igst", "IGST"),
			("total_rcm_tax", "Total RCM Tax"),
		]:
			summary.append(
				{
					"label": _(label) + " (" + currency + ")",
					"value": sum(row[key] for row in data if row["currency"] == currency),
					"datatype": "Currency",
					"currency": currency,
				}
			)
	return columns, data, None, None, summary


def rcm_tax(doc, account_map):
	amounts = dict(cgst=0, sgst=0, igst=0)
	classified = False
	for tax in doc.taxes:
		kind = tax.gst_tax_type or account_map.get(tax.account_head)
		if kind in ("cgst_rcm", "sgst_rcm", "igst_rcm"):
			classified = True
			amounts[kind[:-4]] += (-1 if doc.is_return else 1) * abs(
				flt(tax.base_tax_amount_after_discount_amount)
			)
	amounts["total_rcm_tax"] = sum(amounts.values())
	amounts["tax_status"] = (
		_("RCM accounts identified") if classified else _("No classified RCM tax rows; verify invoice")
	)
	return amounts


def receipt_date(doc):
	if doc.get("custom_rcm_receipt_date"):
		return getdate(doc.custom_rcm_receipt_date)
	dates = set()
	for item in doc.items:
		if not item.pr_detail:
			return None
		receipt = frappe.db.get_value("Purchase Receipt Item", item.pr_detail, "parent")
		if not receipt:
			return None
		record = frappe.db.get_value(
			"Purchase Receipt",
			receipt,
			["docstatus", "posting_date", "company", "supplier", "is_return"],
			as_dict=True,
		)
		if (
			not record
			or record.docstatus != 1
			or record.company != doc.company
			or record.supplier != doc.supplier
			or record.is_return
		):
			return None
		dates.add(getdate(record.posting_date))
	return min(dates) if dates else None


def compliance(doc, as_of):
	received = receipt_date(doc)
	number = doc.get("custom_self_invoice_number")
	issued = doc.get("custom_self_invoice_date")
	result = dict(
		receipt_date=received,
		self_invoice_number=number if issued and getdate(issued) <= as_of else None,
		due_date=None,
		days_remaining=None,
	)
	if doc.is_return:
		return dict(result, status=_("Credit adjustment"))
	if doc.supplier_gstin or doc.gst_category not in ("Unregistered", "Overseas"):
		return dict(
			result,
			status=_("Not Applicable")
			if doc.supplier_gstin or doc.gst_category
			else _("GST registration missing"),
		)
	if doc.get("is_boe_applicable"):
		return dict(result, status=_("Not Applicable"))
	if not received:
		return dict(result, status=_("Receipt date missing"))
	if received < getdate("2024-11-01"):
		return dict(result, status=_("Before Rule 47A effective date"))
	result["due_date"] = add_days(received, 30)
	if number and issued and getdate(issued) <= as_of:
		return dict(
			result, status=_("Completed") if getdate(issued) <= result["due_date"] else _("Completed late")
		)
	if received > as_of:
		return dict(result, status=_("Receipt after As Of Date"))
	if number and not issued:
		return dict(result, status=_("Self invoice date missing"))
	result["days_remaining"] = date_diff(result["due_date"], as_of)
	return dict(result, status=_("Overdue") if result["days_remaining"] < 0 else _("Pending"))
