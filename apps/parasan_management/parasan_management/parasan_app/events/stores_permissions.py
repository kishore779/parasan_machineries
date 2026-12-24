import frappe
from frappe import _
from frappe.utils import flt
from erpnext.stock.get_item_details import LOCKED_RATE_FIELDS
from erpnext.stock.utils import get_stock_balance


def is_restricted_store_user():
	roles = set(frappe.get_roles())
	return "Parasan Stores" in roles and not roles.intersection(
		{"Director", "System Manager", "Stock Manager", "Accounts Manager"}
	)


def mask_store_response(request, response):
	# Mapped documents and several ERPNext pricing methods return raw values instead
	# of going through Document.apply_fieldlevel_read_permissions.
	if not response.is_json or not is_restricted_store_user():
		return

	data = response.get_json()
	if not isinstance(data, dict):
		return

	fields = set(
		frappe.get_all("Property Setter", filters={"property": "permlevel", "value": "1"}, pluck="field_name")
	)
	fields.update(LOCKED_RATE_FIELDS)
	fields.update({"avg_rate", "incoming_rate", "outgoing_rate", "valuation_rate", "rate", "amount"})
	amount_in_words = {"in_words", "base_in_words"}

	def redact(value):
		if isinstance(value, dict):
			for key, child in value.items():
				if key in amount_in_words and isinstance(child, str):
					value[key] = ""
				elif key in fields and isinstance(child, (int, float)):
					value[key] = 0
				elif key in fields and isinstance(child, str) and child:
					try:
						float(child)
					except ValueError:
						pass
					else:
						value[key] = "0"
				else:
					redact(child)
		elif isinstance(value, list):
			for child in value:
				redact(child)

	redact(data)
	method = frappe.form_dict.get("cmd") or request.path.rsplit("/", 1)[-1]
	if method in {"get_stock_balance", "erpnext.stock.utils.get_stock_balance"}:
		message = data.get("message")
		if isinstance(message, list) and len(message) >= 2:
			message[1] = 0
	elif method in {
		"erpnext.stock.get_item_details.get_batch_based_item_price",
		"erpnext.stock.get_item_details.get_valuation_rate",
		"erpnext.stock.utils.get_incoming_rate",
		"erpnext.stock.doctype.stock_entry.stock_entry.get_valuation_rate_for_finished_good_entry",
	}:
		data["message"] = 0

	response.set_data(frappe.as_json(data))


def restore_order_prices(doc, method=None):
	# Stores creates receipts/dispatches from approved orders. The browser does
	# not receive monetary fields, so restore pricing from submitted sources.
	if not is_restricted_store_user():
		return

	purchase = doc.doctype == "Purchase Receipt"
	source_doctype = "Purchase Order" if purchase else "Sales Order"
	source_link = "purchase_order" if purchase else "against_sales_order"
	row_link = "purchase_order_item" if purchase else "so_detail"
	if doc.is_return:
		source_doctype = doc.doctype
		source_link = "return_against"
		row_link = "purchase_receipt_item" if purchase else "dn_detail"

	sources = {}
	for row in doc.items:
		source_name = doc.get(source_link) if doc.is_return else row.get(source_link)
		if not source_name or not row.get(row_link):
			frappe.throw(_("Create the receipt or delivery from its submitted order or original return document."))
		if source_name not in sources:
			source = frappe.get_doc(source_doctype, source_name)
			source.check_permission("read")
			if source.docstatus != 1 or source.company != doc.company:
				frappe.throw(_("The source document must be submitted and belong to this company."))
			sources[source_name] = source

		source = sources[source_name]
		party_field = "supplier" if purchase else "customer"
		source_row = next((item for item in source.items if item.name == row.get(row_link)), None)
		if (
			not source_row
			or source_row.item_code != row.item_code
			or source_row.uom != row.uom
			or source.get(party_field) != doc.get(party_field)
			or source.currency != doc.currency
		):
			frappe.throw(_("The item, unit, party and currency must match the source document."))
		for field in LOCKED_RATE_FIELDS:
			row.set(field, source_row.get(field))
		row.item_tax_rate = source_row.get("item_tax_rate")

	# GST percentage rates and header discount are set by the source order.
	first_source = next(iter(sources.values()), None)
	if not first_source:
		return
	doc.apply_discount_on = first_source.get("apply_discount_on")
	doc.additional_discount_percentage = first_source.get("additional_discount_percentage")
	if not doc.additional_discount_percentage and first_source.get("discount_amount"):
		basis = "grand_total" if doc.apply_discount_on == "Grand Total" else "net_total"
		before_discount = flt(first_source.get(basis)) + flt(first_source.discount_amount)
		if before_discount:
			doc.additional_discount_percentage = 100 * flt(first_source.discount_amount) / before_discount
	doc.discount_amount = 0
	for tax in doc.taxes:
		source_tax = next(
			(
				t for t in first_source.taxes
				if t.account_head == tax.account_head and t.charge_type == tax.charge_type
			),
			None,
		)
		if source_tax and tax.charge_type != "Actual":
			tax.rate = source_tax.rate



def restore_stock_count_valuation(doc, method=None):
	if not is_restricted_store_user():
		return

	if doc.purpose == "Opening Stock":
		frappe.throw(_("Opening stock valuation must be entered by an authorized accounting user."))

	for row in doc.items:
		valuation_rate = get_stock_balance(
			row.item_code,
			row.warehouse,
			doc.posting_date,
			doc.posting_time,
			with_valuation_rate=True,
		)
		if not valuation_rate and flt(row.qty):
			frappe.throw(_("Ask the accounts team to establish the current valuation for {0}.").format(row.item_code))
		row.valuation_rate = valuation_rate
