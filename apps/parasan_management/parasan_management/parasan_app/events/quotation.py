import frappe
from frappe import _
from frappe.utils import flt, getdate


APPROVAL_LIMIT = 5
PURCHASE_ORDER_LIMIT = 100000


def get_selling_price(doc, item):
	price_list = frappe.db.get_single_value("Selling Settings", "selling_price_list")
	if not price_list:
		frappe.throw(_("Configure the default Selling Price List."))
	prices = frappe.get_all(
		"Item Price",
		filters={"item_code": item.item_code, "price_list": price_list, "uom": item.uom, "selling": 1},
		fields=["price_list_rate", "currency", "valid_from", "valid_upto", "customer", "batch_no"],
	)
	valid_prices = []
	transaction_date = getdate(doc.transaction_date)
	for price in prices:
		if price.customer or price.batch_no:
			continue
		if price.valid_from and getdate(price.valid_from) > transaction_date:
			continue
		if price.valid_upto and getdate(price.valid_upto) < transaction_date:
			continue
		valid_prices.append(price)
	if len(valid_prices) != 1:
		frappe.throw(_("Configure a unique selling price for {0} in {1}.").format(item.item_code, price_list))
	price = valid_prices[0]
	if price.currency != doc.currency:
		frappe.throw(_("Selling Price List and Quotation currencies must match."))
	if flt(price.price_list_rate) <= 0:
		frappe.throw(_("Invalid selling price for {0}.").format(item.item_code))
	return flt(price.price_list_rate)


def validate_discount(doc, method=None):
	benchmark_total = 0
	max_item_discount = 0
	for item in doc.items:
		selling_price = get_selling_price(doc, item)
		qty, offered_price = flt(item.qty), flt(item.rate)
		if qty <= 0 or offered_price < 0:
			frappe.throw(_("Invalid quantity or rate in row {0}.").format(item.idx))
		max_item_discount = max(max_item_discount, (selling_price - offered_price) / selling_price * 100)
		benchmark_total += selling_price * qty
	if benchmark_total <= 0:
		frappe.throw(_("Quotation selling price must be greater than zero."))
	effective_discount = (benchmark_total - flt(doc.net_total)) / benchmark_total * 100
	doc.custom_effective_discount_percentage = max(0, effective_discount)
	doc.custom_maximum_item_discount = max(0, max_item_discount)
	doc.custom_director_approval_required = int(
		flt(effective_discount, 6) > APPROVAL_LIMIT or flt(max_item_discount, 6) > APPROVAL_LIMIT
	)


def validate_discount_approval(doc, method=None):
	validate_discount(doc)
	if doc.workflow_state != "Approved":
		frappe.throw(_("Quotation must be approved before submission."))
	if doc.custom_director_approval_required:
		previous = doc.get_doc_before_save()
		if "Director" not in frappe.get_roles():
			frappe.throw(_("Only the Director can approve a quotation discount above 5%."), frappe.PermissionError)
		if not previous or previous.workflow_state != "Pending Director Approval":
			frappe.throw(_("Send the quotation for Director approval first."))


def validate_purchase_order_approval(doc, method=None):
	# base_grand_total includes taxes and is stored in company currency.
	if flt(doc.base_grand_total) <= PURCHASE_ORDER_LIMIT:
		return
	previous = doc.get_doc_before_save()
	if "Director" not in frappe.get_roles():
		frappe.throw(_("Purchase Orders above INR 1,00,000 including GST require Director approval."), frappe.PermissionError)
	if doc.workflow_state != "Approved" or not previous or previous.workflow_state != "Pending Director Approval":
		frappe.throw(_("Send the Purchase Order for Director approval before submitting it."))


def validate_quotation_print(doc, method=None, **kwargs):
	validate_discount(doc)
	if doc.custom_director_approval_required and (
		doc.docstatus != 1 or doc.workflow_state != "Approved"
	):
		frappe.throw(_("A quotation with a discount above 5% requires Director approval before printing."), frappe.PermissionError)


def validate_purchase_order_print(doc, method=None, **kwargs):
	if flt(doc.base_grand_total) > PURCHASE_ORDER_LIMIT and (
		doc.docstatus != 1 or doc.workflow_state != "Approved"
	):
		frappe.throw(_("Purchase Order requires Director approval before it can be printed or sent."), frappe.PermissionError)


def validate_quotation_email(doc, method=None):
	if doc.reference_doctype not in ("Quotation", "Purchase Order") or not doc.reference_name or doc.sent_or_received != "Sent":
		return
	transaction = frappe.get_doc(doc.reference_doctype, doc.reference_name)
	if doc.reference_doctype == "Quotation":
		validate_quotation_print(transaction)
	else:
		validate_purchase_order_print(transaction)
