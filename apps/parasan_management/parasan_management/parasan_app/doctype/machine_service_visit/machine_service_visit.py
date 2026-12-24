import re
from collections import defaultdict

import frappe
import requests
from erpnext.accounts.party import get_default_price_list
from erpnext.stock.get_item_details import get_price_list_rate_for
from erpnext.stock.utils import get_stock_balance
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, flt, getdate, now_datetime

from parasan_management.integration_log import log_api_request


def calculate_warranty(dispatch_date, visit_date):
	dispatch_date, visit_date = getdate(dispatch_date), getdate(visit_date)
	if visit_date < dispatch_date:
		frappe.throw(_("Visit date cannot precede dispatch date."))
	expiry = add_months(dispatch_date, 12)
	return {
		"expiry_date": expiry,
		"warranty_status": "Under Warranty" if visit_date < expiry else "Out of Warranty",
	}


def check_access():
	if not any(frappe.has_permission("Machine Service Visit", p) for p in ("create", "write")):
		frappe.throw(_("Service visit permission required."), frappe.PermissionError)


def machine_details(serial_no, visit_date, for_update=False):
	serial = frappe.get_doc("Serial No", serial_no, for_update=for_update)
	serial.check_permission("select")
	# The stock ledger establishes the latest effective movement, including returns.
	rows = frappe.db.sql(
		"""
		select sle.voucher_type, sle.voucher_no, sle.actual_qty
		from `tabStock Ledger Entry` sle
		join `tabSerial and Batch Bundle` bundle on bundle.name = sle.serial_and_batch_bundle
		join `tabSerial and Batch Entry` entry on entry.parent = bundle.name
		where entry.serial_no = %s and sle.is_cancelled = 0
		order by sle.posting_date desc, sle.posting_time desc, sle.creation desc
		limit 1
	""",
		serial_no,
		as_dict=True,
	)
	if rows:
		if rows[0].voucher_type != "Delivery Note" or rows[0].actual_qty >= 0:
			frappe.throw(_("Serial number has no current valid Delivery Note sale."))
		delivery = frappe.get_doc("Delivery Note", rows[0].voucher_no)
		delivery.check_permission("select")
		if (
			delivery.docstatus != 1
			or delivery.is_return
			or serial.warehouse
			or (serial.customer and serial.customer != delivery.customer)
		):
			frappe.throw(_("Serial number has no current valid Delivery Note sale."))
		customer, company, dispatch_date, delivery_note = (
			delivery.customer, delivery.company, delivery.posting_date, delivery.name
		)
	else:
		# Imported legacy serials can carry verified dispatch metadata without fabricating
		# stock or accounting transactions. Never use this path after any ledger movement.
		if (
			serial.status != "Delivered"
			or serial.warehouse
			or not serial.customer
			 or not serial.company
			 or not serial.get("custom_legacy_dispatch_date")
		):
			frappe.throw(_("Serial number has no valid sale or verified legacy dispatch details."))
		customer, company = serial.customer, serial.company
		dispatch_date, delivery_note = serial.custom_legacy_dispatch_date, None
	frappe.get_doc("Customer", customer).check_permission("select")
	frappe.get_doc("Company", company).check_permission("read")
	warranty = calculate_warranty(dispatch_date, visit_date)
	return dict(
		customer=customer,
		company=company,
		item_code=serial.item_code,
		machine_name=frappe.get_cached_value("Item", serial.item_code, "item_name"),
		delivery_note=delivery_note,
		dispatch_date=dispatch_date,
		warranty_expiry_date=warranty["expiry_date"],
		warranty_status=warranty["warranty_status"],
		visit_charge=0 if warranty["warranty_status"] == "Under Warranty" else 1500,
	)


@frappe.whitelist()
def get_machine_details(serial_no, visit_date):
	check_access()
	return machine_details(serial_no, visit_date)


def selling_price_list(customer, company):
	price_list = get_default_price_list(frappe.get_doc("Customer", customer)) or frappe.db.get_single_value(
		"Selling Settings", "selling_price_list"
	)
	if not price_list or not frappe.db.exists(
		"Price List",
		{
			"name": price_list,
			"enabled": 1,
			"selling": 1,
			"currency": frappe.db.get_value("Company", company, "default_currency"),
		},
	):
		frappe.throw(_("Configure an enabled selling price list in the company currency."))
	return price_list


def part_price(item, customer, price_list, qty, date, required=True):
	rate = get_price_list_rate_for(
		frappe._dict(
			customer=customer,
			price_list=price_list,
			qty=qty,
			uom=item.stock_uom,
			stock_uom=item.stock_uom,
			conversion_factor=1,
			transaction_date=date,
		),
		item.name,
	)
	if rate is None and required:
		frappe.throw(_("Missing selling price for {0} in {1}.").format(item.name, price_list))
	return flt(rate)


@frappe.whitelist()
def get_part_details(item_code, serial_no, visit_date, qty=1):
	check_access()
	machine = machine_details(serial_no, visit_date)
	item = frappe.get_doc("Item", item_code)
	item.check_permission("read")
	if not item.is_stock_item or item.disabled:
		frappe.throw(_("Select an enabled stock item."))
	price_list = selling_price_list(machine["customer"], machine["company"])
	return dict(
		item_name=item.item_name,
		rate=part_price(
			item,
			machine["customer"],
			price_list,
			flt(qty),
			visit_date,
			required=machine["warranty_status"] == "Out of Warranty",
		),
	)


@frappe.whitelist()
def lookup_pincode(pincode):
	check_access()
	pincode = str(pincode)
	service = "Parasan PIN Code Lookup"
	base_url = "https://api.postalpincode.in/pincode/"
	params = {"pincode": pincode[:64]}
	if not re.fullmatch(r"[0-9]{6}", pincode):
		log_api_request(service, base_url, params, error="Invalid six-digit PIN code", sent=False)
		return {"warning": _("Enter a six-digit PIN code."), "status": _("Lookup failed: invalid PIN code. Enter district and state manually.")}
	url = f"{base_url}{pincode}"
	response = None
	result = None
	try:
		response = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
		response.raise_for_status()
		result = response.json()[0]
		if result["Status"] != "Success" or not result.get("PostOffice"):
			log_api_request(service, url, params, response=response, result=result, error="PIN code not found")
			return {"warning": _("PIN code was not found."), "status": _("Lookup failed: PIN code not found. Enter district and state manually.")}
		office = result["PostOffice"][0]
		if not office.get("District") or not office.get("State"):
			raise ValueError("Incomplete postal response")
		log_api_request(service, url, params, response=response, result=result)
		return {"district": office["District"], "state": office["State"], "status": _("PIN lookup successful.")}
	except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
		log_api_request(service, url, params, response=response, result=result, error=str(exc) or type(exc).__name__)
		frappe.log_error(title="Machine Service Visit PIN lookup")
		return {"warning": _("PIN lookup unavailable. Enter district and state manually."), "status": _("Lookup failed: postal service unavailable. Enter district and state manually.")}


class MachineServiceVisit(Document):
	def validate(self):
		old_state = None
		if not self.is_new():
			old_state = frappe.db.get_value(self.doctype, self.name, "workflow_state", for_update=True)
		if old_state == "Closed":
			frappe.throw(_("Closed service visits cannot be edited."))
		state = self.workflow_state or "Planned"
		if state not in {
			None: ("Planned",),
			"Planned": ("Planned", "Visited"),
			"Visited": ("Visited", "Closed"),
		}.get(old_state, ()):
			frappe.throw(_("Invalid service visit transition."))
		if state == "Closed" and not ({"Director", "Service Visit Approver"} & set(frappe.get_roles())):
			frappe.throw(_("Only the Director or an authorized service visit approver can close a visit."), frappe.PermissionError)
		self.workflow_state = self.status = state
		self.update(machine_details(self.serial_no, self.visit_date, for_update=state == "Closed"))
		if not frappe.db.exists(
			"Employee", {"name": self.employee, "company": self.company, "status": "Active"}
		):
			frappe.throw(_("Select an active employee in the visit company."))
		self.stock_entry = self.sales_invoice = self.closed_by = self.closed_on = None
		self.validate_parts()
		if state == "Closed":
			if not (self.work_done or "").strip():
				frappe.throw(_("Work Done is required to close the visit."))
			# Keep partial stock and invoice writes out of the caller's transaction even
			# if a server-side caller catches the closure error.
			frappe.db.savepoint("machine_service_visit_close")
			try:
				self.close_visit()
			except Exception:
				frappe.db.rollback(save_point="machine_service_visit_close")
				raise

	def validate_parts(self):
		totals = defaultdict(float)
		price_list = selling_price_list(self.customer, self.company) if self.parts_used else None
		for row in self.parts_used:
			item = frappe.get_doc("Item", row.item_code)
			item.check_permission("read")
			warehouse = frappe.get_doc("Warehouse", row.warehouse)
			warehouse.check_permission("read")
			if not item.is_stock_item or item.disabled or flt(row.qty) <= 0:
				frappe.throw(
					_("Row {0}: select an enabled stock item and positive quantity.").format(row.idx)
				)
			if warehouse.company != self.company or warehouse.is_group or warehouse.disabled:
				frappe.throw(_("Row {0}: select an enabled warehouse in the visit company.").format(row.idx))
			row.item_name = item.item_name
			row.rate = part_price(
				item,
				self.customer,
				price_list,
				row.qty,
				self.visit_date,
				required=self.warranty_status == "Out of Warranty",
			)
			row.amount = flt(row.qty * row.rate, row.precision("amount"))
			totals[row.item_code, row.warehouse] += row.qty
		for (item, warehouse), qty in sorted(totals.items()):
			if self.status == "Closed":
				frappe.db.get_value(
					"Bin", {"item_code": item, "warehouse": warehouse}, "name", for_update=True
				)
			if get_stock_balance(item, warehouse, posting_date=self.visit_date, posting_time="23:59:59") < qty:
				frappe.throw(_("Insufficient stock of {0} in {1}.").format(item, warehouse))

	def close_visit(self):
		for doctype in ("Stock Entry", "Sales Invoice"):
			if frappe.db.exists(doctype, {"custom_machine_service_visit": self.name}):
				frappe.throw(_("A related {0} already exists for this visit.").format(doctype))
		company = frappe.get_doc("Company", self.company)
		covered = self.warranty_status == "Under Warranty"
		if company.default_currency != "INR":
			frappe.throw(_("Machine service charges require an INR company."))
		if self.parts_used:
			account = (
				company.custom_warranty_expense_account
				if covered
				else company.custom_billable_service_cost_account
			)
			if not account or not frappe.db.exists(
				"Account", {"name": account, "company": self.company, "is_group": 0, "root_type": "Expense"}
			):
				frappe.throw(_("Configure the appropriate service expense account on Company."))
			if not company.cost_center:
				frappe.throw(_("Configure a default company cost center."))
			entry = frappe.new_doc("Stock Entry")
			entry.update(
				dict(
					company=self.company,
					purpose="Material Issue",
					stock_entry_type="Material Issue",
					posting_date=self.visit_date,
					set_posting_time=1,
					custom_machine_service_visit=self.name,
				)
			)
			for row in self.parts_used:
				stock_uom = frappe.get_cached_value("Item", row.item_code, "stock_uom")
				entry.append(
					"items",
					dict(
						item_code=row.item_code,
						s_warehouse=row.warehouse,
						qty=row.qty,
						conversion_factor=1,
						uom=stock_uom,
						stock_uom=stock_uom,
						expense_account=account,
						cost_center=company.cost_center,
					),
				)
			entry.flags.ignore_permissions = True
			entry.insert()
			entry.submit()
			self.stock_entry = entry.name
		if not covered:
			service_item = company.custom_service_visit_item
			if not service_item or not frappe.db.exists(
				"Item", {"name": service_item, "is_stock_item": 0, "is_sales_item": 1, "disabled": 0}
			):
				frappe.throw(_("Configure an enabled non-stock service sales item on Company."))
			price_list = selling_price_list(self.customer, self.company)
			invoice = frappe.new_doc("Sales Invoice")
			invoice.update(
				dict(
					customer=self.customer,
					company=self.company,
					posting_date=self.visit_date,
					set_posting_time=1,
					selling_price_list=price_list,
					currency="INR",
					update_stock=0,
					ignore_pricing_rule=1,
					custom_machine_service_visit=self.name,
				)
			)
			for row in self.parts_used:
				invoice.append(
					"items",
					dict(
						item_code=row.item_code,
						qty=row.qty,
						rate=row.rate,
						uom=frappe.get_cached_value("Item", row.item_code, "stock_uom"),
						conversion_factor=1,
						price_list_rate=row.rate,
						warehouse=row.warehouse,
					),
				)
			invoice.append(
				"items",
				dict(
					item_code=service_item, qty=1, rate=self.visit_charge, price_list_rate=self.visit_charge
				),
			)
			invoice.flags.ignore_permissions = True
			invoice.set_missing_values()
			for line, rate in zip(
				invoice.items, [r.rate for r in self.parts_used] + [self.visit_charge], strict=True
			):
				line.rate = line.price_list_rate = rate
			invoice.insert()
			self.sales_invoice = invoice.name
		self.closed_by = frappe.session.user
		self.closed_on = now_datetime()

	def on_trash(self):
		if frappe.db.get_value(self.doctype, self.name, "workflow_state", for_update=True) == "Closed":
			frappe.throw(_("Closed service visits cannot be deleted."))
