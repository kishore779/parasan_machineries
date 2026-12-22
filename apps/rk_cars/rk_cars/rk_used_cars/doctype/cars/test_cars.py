# Copyright (c) 2026, kishore and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_months, today

from rk_cars.rk_used_cars.validate_car import calculate_vehicle_value


# On IntegrationTestCase, the doctype test records and all
# link-field test record dependencies are recursively loaded
# Use these module variables to add/remove to/from that list
EXTRA_TEST_RECORD_DEPENDENCIES = []  # eg. ["User"]
IGNORE_TEST_RECORD_DEPENDENCIES = ["Purchase Invoice", "Warehouse", "Item", "Sales Invoice"]



class IntegrationTestCars(IntegrationTestCase):
	"""
	Integration tests for Cars.
	Use this class for testing interactions between multiple components.
	"""

	def test_monthly_valuation_creates_history(self):
		purchase_date = add_months(today(), -2)
		car = frappe.get_doc(
			{
				"doctype": "Cars",
				"chassis_number": f"TEST-{frappe.generate_hash(length=12)}",
				"registration_number": "KA01AB1234",
				"manufacturing_year": 2020,
				"mileage": 1000,
				"status": "Available",
				"purchase_date": purchase_date,
				"purchase_price": 10000,
				"monthly_valuation_rate": 5,
			}
		).insert(ignore_permissions=True)

		calculate_vehicle_value(car)
		car.reload()

		self.assertEqual(car.estimated_market_value, 9025)
		self.assertEqual(
			str(car.last_valuation_date),
			str(add_months(purchase_date, 2)),
		)
		self.assertEqual(
			frappe.db.count("Vehicle Valuation History", {"car": car.name}),
			2,
		)
