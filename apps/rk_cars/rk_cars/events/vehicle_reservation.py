import frappe
from frappe import _
from frappe.utils import flt, getdate, today


def validate_booking(doc, method=None):
    if not doc.vehicle:
        frappe.throw(_("Please select a vehicle"))

    if not doc.customer:
        frappe.throw(_("Please select a customer"))

    if getdate(doc.booking_date) < getdate(today()):
        frappe.throw(_("Booking Date cannot be in the past"))

    if getdate(doc.expiry_date) <= getdate(doc.booking_date):
        frappe.throw(
            _("Expiry Date must be after Booking Date")
        )

    if flt(doc.booking_amount) < 0:
        frappe.throw(
            _("Booking Amount cannot be negative")
        )

def check_vehicle_availability(doc):
    vehicle = frappe.get_doc("Cars", doc.vehicle)

    if vehicle.status == "Sold":
        frappe.throw(_("This vehicle has already been sold"))

    if vehicle.status == "Reserved":
        frappe.throw(_("This vehicle is already reserved"))

    existing = frappe.db.exists(
        "Vehicle Booking",
        {
            "vehicle": doc.vehicle,
            "booking_status": "Confirmed",
            "docstatus": 1,
            "name": ["!=", doc.name or ""]
        }
    )

    if existing:
        frappe.throw(
            _("Vehicle already booked under {0}").format(existing)
        )

def before_submit_booking(doc, method=None):
    validate_booking(doc)

    # Lock the Vehicle row until this transaction finishes.
    # This prevents simultaneous bookings of the same car.
    frappe.db.sql(
        """
        SELECT name
        FROM `tabVehicle`
        WHERE name = %s
        FOR UPDATE
        """,
        (doc.vehicle,),
    )

    check_vehicle_availability(doc)


def on_submit_booking(doc, method=None):
    doc.db_set("booking_status", "Confirmed")

    frappe.db.set_value(
        "Vehicle",
        doc.vehicle,
        "status",
        "Reserved",
    )


def on_cancel_booking(doc, method=None):
    # Serialize changes to the Vehicle record.
    frappe.db.sql(
        """
        SELECT name
        FROM `tabVehicle`
        WHERE name = %s
        FOR UPDATE
        """,
        (doc.vehicle,),
    )

    # Only release a vehicle if it has not been sold
    # and this booking still represents its reservation.
    vehicle_status = frappe.db.get_value(
        "Vehicle", doc.vehicle, "status"
    )

    if vehicle_status == "Reserved":
        other_booking = frappe.db.exists(
            "Vehicle Booking",
            {
                "vehicle": doc.vehicle,
                "booking_status": "Confirmed",
                "docstatus": 1,
                "name": ["!=", doc.name],
            },
        )

        if not other_booking:
            frappe.db.set_value(
                "Vehicle",
                doc.vehicle,
                "status",
                "Available",
            )

    doc.db_set("booking_status", "Cancelled")