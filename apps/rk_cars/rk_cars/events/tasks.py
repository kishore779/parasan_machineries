import frappe
from frappe.utils import today, getdate

from ..rk_used_cars.validate_car import calculate_vehicle_value

def update_vehicle_values():
    cars = frappe.get_all(
        "Cars",
        filters={"status": "Available"},
        pluck="name"
    )

    for name in cars:
        car = frappe.get_doc("Cars", name)

        if not car.purchase_date:
            continue
        calculate_vehicle_value(car)



def expire_vehicle_bookings():
    bookings = frappe.get_all(
        "Vehicle Booking",
        filters={
            "booking_status": "Confirmed",
            "docstatus": 1,
            "expiry_date": ["<", today()],
        },
        pluck="name",
    )

    for name in bookings:
        booking = frappe.get_doc("Vehicle Booking", name)

        # Lock the vehicle before changing its reservation.
        frappe.db.sql(
            """
            SELECT name
            FROM `tabVehicle`
            WHERE name = %s
            FOR UPDATE
            """,
            (booking.vehicle,),
        )

        # Recheck after acquiring the lock.
        status, expiry_date = frappe.db.get_value(
            "Vehicle Booking",
            name,
            ["booking_status", "expiry_date"],
        )

        if status != "Confirmed":
            continue

        if getdate(expiry_date) >= getdate(today()):
            continue

        booking.db_set("booking_status", "Expired")

        vehicle_status = frappe.db.get_value(
            "Vehicle", booking.vehicle, "status"
        )

        if vehicle_status == "Reserved":
            frappe.db.set_value(
                "Vehicle",
                booking.vehicle,
                "status",
                "Available",
            )