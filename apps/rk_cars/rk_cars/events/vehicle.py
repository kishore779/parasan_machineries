
import re

import frappe
from frappe import _
from frappe.utils import flt, getdate, today


def validate_vehicle(doc, method=None):
    validate_registration_number(doc)
    validate_chassis_number(doc)
    validate_manufacturing_year(doc)
    validate_mileage(doc)
    validate_purchase_details(doc)
    validate_valuation(doc)
    validate_status(doc)


def validate_registration_number(doc):
    if not doc.registration_number:
        frappe.throw(_("Registration Number is required"))

    registration = re.sub(
        r"[\s-]+", "", doc.registration_number.upper()
    )

    if not re.fullmatch(
        r"[A-Z]{2}[0-9]{1,2}[A-Z]{1,3}[0-9]{1,4}",
        registration
    ):
        frappe.throw(_("Invalid Indian Registration Number"))

    doc.registration_number = registration


def validate_chassis_number(doc):
    if not doc.chassis_number:
        frappe.throw(_("Chassis Number is required"))

    chassis = doc.chassis_number.strip().upper()

    if len(chassis) != 17:
        frappe.throw(_("Chassis Number must be a valid 17-character VIN"))

    duplicate = frappe.db.exists(
        "Vehicle",
        {
            "chassis_number": chassis,
            "name": ["!=", doc.name or ""]
        }
    )

    if duplicate:
        frappe.throw(
            _("Chassis Number already exists in Vehicle {0}")
            .format(duplicate)
        )

    doc.chassis_number = chassis


def validate_manufacturing_year(doc):
    if doc.manufacturing_year is None:
        frappe.throw(_("Manufacturing Year is required"))

    year = int(doc.manufacturing_year)
    current_year = getdate(today()).year

    if year < 1886 or year > current_year:
        frappe.throw(_("Invalid Manufacturing Year"))


def validate_mileage(doc):
    if doc.mileage is None or flt(doc.mileage) < 0:
        frappe.throw(_("Mileage cannot be negative"))


def validate_purchase_details(doc):
    if not doc.purchase_date:
        frappe.throw(_("Purchase Date is required"))

    if getdate(doc.purchase_date) > getdate(today()):
        frappe.throw(_("Purchase Date cannot be in the future"))

    if flt(doc.purchase_price) <= 0:
        frappe.throw(_("Purchase Price must be greater than zero"))


def validate_valuation(doc):
    rate = flt(doc.monthly_valuation_rate)

    if rate < 0 or rate > 100:
        frappe.throw(
            _("Monthly Valuation Rate must be between 0 and 100")
        )

    if flt(doc.estimated_market_value) < 0:
        frappe.throw(_("Estimated Market Value cannot be negative"))


def validate_status(doc):
    allowed_statuses = ("Available", "Reserved", "Sold")

    if doc.status not in allowed_statuses:
        frappe.throw(_("Invalid Vehicle Status"))
