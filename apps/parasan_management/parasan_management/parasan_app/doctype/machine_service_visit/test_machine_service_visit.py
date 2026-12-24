from unittest.mock import Mock, patch

import frappe
import requests
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

# ERPNext test helpers bootstrap their own linked records.
IGNORE_TEST_RECORD_DEPENDENCIES = [
	"Serial No",
	"Customer",
	"Item",
	"Company",
	"Delivery Note",
	"Employee",
	"Workflow State",
	"Stock Entry",
	"Sales Invoice",
	"User",
	"Warehouse",
]

from .machine_service_visit import calculate_warranty, lookup_pincode


class TestMachineServiceVisit(IntegrationTestCase):
	def test_warranty_boundaries(self):
		self.assertEqual(
			calculate_warranty("2024-02-29", "2025-02-27"),
			{
				"expiry_date": getdate("2025-02-28"),
				"warranty_status": "Under Warranty",
			},
		)
		self.assertEqual(calculate_warranty("2024-02-29", "2025-02-28")["warranty_status"], "Out of Warranty")
		with self.assertRaises(frappe.ValidationError):
			calculate_warranty("2025-01-01", "2024-12-31")

	@patch("parasan_management.integration_log.create_request_log")
	@patch("requests.get")
	def test_pincode(self, get, create_log):
		get.return_value = Mock()
		get.return_value.status_code = 200
		get.return_value.json.return_value = [
			{"Status": "Success", "PostOffice": [{"District": "Erode", "State": "Tamil Nadu"}]}
		]
		result = lookup_pincode("638001")
		self.assertEqual(result["district"], "Erode")
		self.assertEqual(result["state"], "Tamil Nadu")
		self.assertEqual(create_log.call_args.kwargs["status"], "Completed")
		self.assertEqual(create_log.call_args.kwargs["output"]["http_status"], 200)
		self.assertIn("warning", lookup_pincode("123"))
		self.assertFalse(create_log.call_args.args[0]["sent"])
		self.assertEqual(create_log.call_args.kwargs["status"], "Failed")
		get.assert_called_once()
		get.return_value.json.return_value = [{"Status": "Error", "PostOffice": None}]
		self.assertIn("warning", lookup_pincode("638001"))
		self.assertEqual(create_log.call_args.kwargs["error"], "PIN code not found")
		get.side_effect = requests.Timeout()
		with patch("frappe.log_error") as log:
			self.assertIn("warning", lookup_pincode("638001"))
			log.assert_called_once()
		self.assertEqual(create_log.call_args.kwargs["status"], "Failed")
		self.assertEqual(create_log.call_args.kwargs["error"], "Timeout")
		self.assertEqual(create_log.call_count, 4)

	def test_closure_transactions(self):
		from erpnext.setup.doctype.employee.test_employee import make_employee
		from erpnext.stock.doctype.delivery_note.test_delivery_note import create_delivery_note
		from erpnext.stock.doctype.item.test_item import make_item
		from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry
		from erpnext.stock.serial_batch_bundle import get_serial_nos
		from frappe.model.workflow import WorkflowTransitionError, apply_workflow
		from frappe.utils import add_months, nowdate

		from .machine_service_visit import get_machine_details

		company = "_Test Company"
		warehouse = "_Test Warehouse - _TC"
		machine = make_item(properties={"has_serial_no": 1, "serial_no_series": "MSV-.#####"})
		part = make_item()
		service = make_item(properties={"is_stock_item": 0})
		employee = make_employee("msv-test@example.com", company)
		frappe.db.set_value(
			"Company",
			company,
			{
				"custom_warranty_expense_account": "Cost of Goods Sold - _TC",
				"custom_billable_service_cost_account": "Cost of Goods Sold - _TC",
				"custom_service_visit_item": service.name,
			},
		)
		frappe.db.set_single_value("Selling Settings", "selling_price_list", "Standard Selling")
		frappe.db.set_value("Customer", "_Test Customer", "default_price_list", "Standard Selling")
		frappe.get_doc(
			doctype="Item Price",
			item_code=part.name,
			price_list="Standard Selling",
			price_list_rate=250,
			uom=part.stock_uom,
		).insert()
		receipt = make_stock_entry(item_code=machine.name, qty=1, to_warehouse=warehouse, rate=100)
		serial = get_serial_nos(receipt.items[0].serial_and_batch_bundle)[0]
		delivery = create_delivery_note(item=machine.name, serial_no=[serial], qty=1)
		make_stock_entry(item_code=part.name, qty=5, to_warehouse=warehouse, rate=100)
		self.assertEqual(get_machine_details(serial, nowdate())["delivery_note"], delivery.name)

		def visit(date):
			doc = frappe.get_doc(
				doctype="Machine Service Visit",
				serial_no=serial,
				visit_date=date,
				employee=employee,
				work_done="Repaired",
			)
			doc.append("parts_used", {"item_code": part.name, "warehouse": warehouse, "qty": 1})
			doc.insert()
			doc.workflow_state = "Visited"
			doc.save()
			return doc

		covered = visit(nowdate())
		covered.workflow_state = "Closed"
		covered.save()
		self.assertEqual(covered.visit_charge, 0)
		self.assertEqual(covered.parts_used[0].rate, 250)
		self.assertEqual(covered.parts_used[0].amount, 250)
		self.assertEqual(frappe.db.get_value("Stock Entry", covered.stock_entry, "docstatus"), 1)
		self.assertFalse(covered.sales_invoice)
		with self.assertRaises(frappe.ValidationError):
			covered.save()
		with self.assertRaises(frappe.ValidationError):
			covered.delete()

		billable = visit(add_months(nowdate(), 12))
		billable.workflow_state = "Closed"
		billable.save()
		invoice = frappe.get_doc("Sales Invoice", billable.sales_invoice)
		self.assertEqual(invoice.docstatus, 0)
		self.assertEqual(invoice.update_stock, 0)
		self.assertEqual([row.rate for row in invoice.items], [250, 1500])
		self.assertEqual(frappe.db.count("Stock Entry", {"custom_machine_service_visit": billable.name}), 1)
		self.assertEqual(frappe.db.count("Sales Invoice", {"custom_machine_service_visit": billable.name}), 1)

		# Aggregate stock check across duplicate rows (three units remain).
		excess = visit(nowdate())
		excess.append("parts_used", {"item_code": part.name, "warehouse": warehouse, "qty": 3})
		with self.assertRaises(frappe.ValidationError):
			excess.save()

		# A failed second transaction must roll back the stock issue and closure.
		failed = visit(add_months(nowdate(), 12))
		frappe.db.savepoint("before_failed_closure")
		frappe.db.set_value("Company", company, "custom_service_visit_item", None)
		failed.workflow_state = "Closed"
		with self.assertRaises(frappe.ValidationError):
			failed.save()
		self.assertFalse(frappe.db.exists("Stock Entry", {"custom_machine_service_visit": failed.name}))
		frappe.db.rollback(save_point="before_failed_closure")
		self.assertEqual(frappe.db.get_value(failed.doctype, failed.name, "status"), "Visited")
		self.assertFalse(frappe.db.exists("Stock Entry", {"custom_machine_service_visit": failed.name}))
		self.assertFalse(frappe.db.exists("Sales Invoice", {"custom_machine_service_visit": failed.name}))

		unauthorized = visit(nowdate())
		unauthorized.workflow_state = "Closed"
		with patch("frappe.get_roles", return_value=["Maintenance User"]):
			with self.assertRaises(frappe.PermissionError):
				unauthorized.validate()
		self.assertFalse(frappe.db.exists("Stock Entry", {"custom_machine_service_visit": unauthorized.name}))

		# Verify real workflow authorization using ordinary business users.
		technician = frappe.get_doc("User", "msv-test@example.com")
		technician.add_roles("Maintenance User", "Sales User", "Stock User")
		approver_email = "msv-approver@example.com"
		make_employee(approver_email, company, create_user_permission=0)
		frappe.get_doc("User", approver_email).add_roles(
			"Maintenance Manager", "Maintenance User", "Sales User", "Stock User"
		)
		no_parts = frappe.get_doc(
			doctype="Machine Service Visit",
			serial_no=serial,
			visit_date=add_months(nowdate(), 12),
			employee=employee,
			work_done="Inspected",
		).insert()
		try:
			frappe.set_user(technician.name)
			apply_workflow(no_parts.as_dict(), "Mark Visited")
			no_parts.reload()
			with self.assertRaises(WorkflowTransitionError):
				apply_workflow(no_parts.as_dict(), "Close Visit")
			frappe.set_user(approver_email)
			apply_workflow(no_parts.as_dict(), "Close Visit")
			no_parts.reload()
			self.assertEqual(no_parts.closed_by, approver_email)
			self.assertFalse(no_parts.stock_entry)
			self.assertEqual(len(frappe.get_doc("Sales Invoice", no_parts.sales_invoice).items), 1)
		finally:
			frappe.set_user("Administrator")

		# Returning the machine invalidates the previous delivery.
		from erpnext.stock.doctype.delivery_note.delivery_note import make_sales_return

		return_note = make_sales_return(delivery.name)
		return_note.insert()
		return_note.submit()
		with self.assertRaises(frappe.ValidationError):
			get_machine_details(serial, nowdate())
