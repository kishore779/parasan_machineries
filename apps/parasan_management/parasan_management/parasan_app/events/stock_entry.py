import frappe
from frappe import _


def validate_production_access(doc, method=None):
	roles = set(frappe.get_roles())
	if "Parasan Production" not in roles or roles.intersection(
		{"Director", "System Manager", "Stock Manager", "Manufacturing Manager"}
	):
		return

	if doc.purpose not in {
		"Material Transfer for Manufacture",
		"Material Consumption for Manufacture",
		"Manufacture",
		"Disassemble",
	}:
		frappe.throw(_("Production users can only post manufacturing stock entries."), frappe.PermissionError)
