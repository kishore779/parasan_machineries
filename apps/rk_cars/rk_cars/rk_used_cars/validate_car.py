from frappe.utils import (
    flt,
    add_months,
    today,
    getdate
)
import frappe

def calculate_vehicle_value(car, as_of_date=None):
    as_of_date = getdate(as_of_date or today())
    purchase_date = getdate(car.purchase_date)

    if purchase_date > as_of_date:
        return

    purchase_price = flt(car.purchase_price)
    rate = flt(car.monthly_valuation_rate)

    if not 0 <= rate <= 100:
        frappe.throw("Monthly Valuation Rate must be between 0 and 100")

    if purchase_price <= 0:
        frappe.throw("Purchase Price must be greater than 0")

    last_date = getdate(
        car.last_valuation_date or purchase_date
    )

    current_value = flt(
        car.estimated_market_value
        if car.last_valuation_date
        else purchase_price,
        2
    )

    # Process only complete monthly periods
    while add_months(last_date, 1) <= as_of_date:
        next_date = add_months(last_date, 1)

        reduction = flt(current_value * rate / 100, 2)
        new_value = flt(current_value - reduction, 2)

        history = frappe.get_doc({
            "doctype": "Vehicle Valuation History",
            "car": car.name,
            "valuation_date": next_date,
            "previous_value": current_value,
            "valuation_rate": rate,
            "value_reduction": reduction,
            "new_value": new_value,
        })

        history.insert(ignore_permissions=True)

        current_value = new_value
        last_date = next_date

    car.db_set({
        "estimated_market_value": current_value,
        "last_valuation_date": last_date,
    }, update_modified=False)