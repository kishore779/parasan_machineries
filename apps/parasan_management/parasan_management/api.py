import math

import frappe
import requests
from datetime import date
from erpnext import get_default_company
from erpnext.accounts.utils import get_fiscal_year
from erpnext.stock.reorder_item import get_items_for_reorder
from frappe import _
from frappe.desk.query_report import run
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, now_datetime, today

FX_CACHE_KEY = "parasan_home_exchange_rates"
FX_REFRESH_KEY = "parasan_home_exchange_refresh"


def dashboard_company(company=None):
	company = company or get_default_company()
	allowed = frappe.get_list("Company", filters={"default_currency": "INR"}, pluck="name", limit=0)
	if not company and len(allowed) == 1:
		company = allowed[0]
	if not company or company not in allowed:
		frappe.throw(_("Select an accessible INR company."), frappe.PermissionError)
	return company


def total(doctype, filters, field=None):
	frappe.has_permission(doctype, "read", throw=True)
	aggregate = {"SUM": field, "as": "total"} if field else {"COUNT": "name", "as": "total"}
	rows = frappe.get_list(doctype, filters=filters, fields=[aggregate], order_by=None)
	return flt(rows[0].total) if rows else 0


def report_rows(report, filters):
	return [
		row
		for row in run(report, filters=filters, ignore_prepared_report=True, are_default_filters=False)[
			"result"
		]
		if isinstance(row, dict)
	]


def stock_value(company):
	filters = {"company": company, "from_date": today(), "to_date": today()}
	warehouses = set(
		frappe.get_list("Warehouse", filters={"company": company, "is_group": 0}, pluck="name", limit=0)
	)
	items = set(frappe.get_list("Item", pluck="name", limit=0))
	rows = report_rows("Stock Balance", filters)
	return sum(
		flt(row.get("bal_val"))
		for row in rows
		if row.get("warehouse") in warehouses and row.get("item_code") in items
	)


def outstanding(company, report, party_type):
	filters = {"company": company, "report_date": today(), "party_type": party_type}
	return sum(
		flt(row.get("outstanding"))
		for row in report_rows(report, filters)
		if row.get("party") and row.get("voucher_no")
	)


def low_stock(company):
	# ERPNext reorders against projected quantity, including configured warehouse groups.
	frappe.has_permission("Item", "read", throw=True)
	frappe.has_permission("Bin", "read", throw=True)
	warehouses = frappe.get_list(
		"Warehouse",
		filters={"company": company, "disabled": 0},
		fields=["name", "lft", "rgt", "is_group"],
		limit=0,
	)
	warehouse_map = {row.name: row for row in warehouses}
	items = set(frappe.get_list("Item", filters={"disabled": 0, "is_stock_item": 1}, pluck="name", limit=0))
	reorder = {item: rows for item, rows in get_items_for_reorder().items() if item in items}
	if not reorder or not warehouses:
		return []
	bins = frappe.get_list(
		"Bin",
		filters={"item_code": ["in", list(reorder)], "warehouse": ["in", list(warehouse_map)]},
		fields=["item_code", "warehouse", "projected_qty"],
		limit=0,
	)
	quantities = {(row.item_code, row.warehouse): flt(row.projected_qty) for row in bins}
	below = set()
	for item, rows in reorder.items():
		for row in rows:
			warehouse = warehouse_map.get(row.warehouse_group or row.warehouse)
			if not warehouse or row.warehouse not in warehouse_map or not flt(row.warehouse_reorder_level):
				continue
			projected = sum(
				quantities.get((item, leaf.name), 0)
				for leaf in warehouses
				if not leaf.is_group and warehouse.lft <= leaf.lft and leaf.rgt <= warehouse.rgt
			)
			if projected <= flt(row.warehouse_reorder_level):
				below.add(item)
	return sorted(below)


@frappe.whitelist()
def get_dashboard_card(filters=None):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	company = dashboard_company(filters.company)
	metric = filters.metric
	base = {"company": company}
	route_options = dict(base)
	currency = metric in ("sales", "bank", "stock", "receivable", "payable")
	if metric == "sales":
		route_options.update(
			docstatus=1, posting_date=["between", [str(get_first_day(today())), str(get_last_day(today()))]]
		)
		value = total("Sales Invoice", route_options, "base_net_total")
		route = ["List", "Sales Invoice"]
	elif metric == "bank":
		frappe.has_permission("GL Entry", "read", throw=True)
		accounts = frappe.get_list(
			"Account",
			filters={"company": company, "account_type": "Bank", "is_group": 0},
			pluck="name",
			limit=0,
		)
		gl_filters = dict(base, account=["in", accounts], is_cancelled=0, posting_date=["<=", today()])
		value = (
			total("GL Entry", gl_filters, "debit") - total("GL Entry", gl_filters, "credit")
			if accounts
			else 0
		)
		route = ["query-report", "General Ledger"]
		route_options.update(account=accounts, from_date="1900-01-01", to_date=today())
		if not accounts:
			route = ["List", "Account"]
			route_options = dict(base, account_type="Bank", is_group=0)
	elif metric == "stock":
		value = stock_value(company)
		route = ["query-report", "Stock Balance"]
		route_options.update(from_date=today(), to_date=today())
	elif metric in ("receivable", "payable"):
		report, party_type = (
			("Accounts Receivable", "Customer")
			if metric == "receivable"
			else ("Accounts Payable", "Supplier")
		)
		value = outstanding(company, report, party_type)
		route = ["query-report", report]
		route_options.update(report_date=today(), party_type=party_type)
	elif metric == "low_stock":
		items = low_stock(company)
		value = len(items)
		route = ["List", "Item"]
		route_options = {"name": ["in", items]} if items else {"name": ["=", ""]}
	elif metric == "dispatch":
		route_options.update(
			docstatus=1, per_delivered=["<", 100], status=["not in", ["Closed", "Completed"]]
		)
		value = total("Sales Order", route_options)
		route = ["List", "Sales Order"]
	elif metric == "visits":
		route_options.update(
			visit_date=["between", [str(get_first_day(today())), str(get_last_day(today()))]]
		)
		value = total("Machine Service Visit", route_options)
		route = ["List", "Machine Service Visit"]
	else:
		frappe.throw(_("Unknown dashboard card."))
	return {
		"value": flt(value, 2) if currency else int(value),
		"fieldtype": "Currency" if currency else "Int",
		"route": route,
		"route_options": route_options,
	}


@frappe.whitelist()
def get_monthly_sales(filters=None, **kwargs):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	company = dashboard_company(filters.company)
	fiscal_year = get_fiscal_year(today(), company=company, verbose=0, raise_on_missing=False)
	if not fiscal_year:
		frappe.throw(_("Configure a fiscal year for the selected company."))
	start, end = getdate(fiscal_year[1]), min(getdate(fiscal_year[2]), getdate(today()))
	labels, values = [], []
	while start <= end:
		month_end = min(getdate(get_last_day(start)), end)
		labels.append(start.strftime("%b %Y"))
		values.append(
			total(
				"Sales Invoice",
				{
					"company": company,
					"docstatus": 1,
					"posting_date": ["between", [str(start), str(month_end)]],
				},
				"base_net_total",
			)
		)
		start = getdate(add_days(month_end, 1))
	return {"labels": labels, "datasets": [{"name": _("Net Sales (INR)"), "values": values}], "type": "bar"}


def fetch_exchange_rates():
	end = getdate(today())
	start = getdate(add_days(end, -29))
	series = {}
	for currency in ("USD", "EUR"):
		response = requests.get(
			"https://api.frankfurter.dev/v2/rates",
			params={
				"base": currency,
				"quotes": "INR",
				"from": str(start),
				"to": str(end),
			},
			timeout=8,
		)
		response.raise_for_status()
		rates = {}
		for row in response.json():
			rate = float(row["rate"])
			day = date.fromisoformat(row["date"])
			if (
				row["base"] == currency
				and row["quote"] == "INR"
				and start <= day <= end
				and math.isfinite(rate)
				and rate > 0
			):
				rates[str(day)] = rate
		if not rates:
			raise ValueError("No valid Frankfurter rates")
		series[currency] = rates
	# Use common publication dates; weekends and holidays do not fabricate prices.
	labels = sorted(set(series["USD"]) & set(series["EUR"]))
	if not labels:
		raise ValueError("No common exchange rate dates")
	return {
		"labels": labels,
		"datasets": [
			{"name": currency + " / INR", "values": [series[currency][day] for day in labels]}
			for currency in ("USD", "EUR")
		],
		"type": "line",
		"updated_at": str(now_datetime()),
		"stale": False,
		"warning": None,
	}


@frappe.whitelist()
def get_exchange_rates(**kwargs):
	if frappe.session.user == "Guest":
		frappe.throw(_("Login required."), frappe.PermissionError)
	cache = frappe.cache
	# Both the chart and its status block share the last successful snapshot.
	with cache.lock(cache.make_key("parasan_home_fx_lock"), timeout=30, blocking_timeout=20):
		snapshot = cache.get_value(FX_CACHE_KEY, use_local_cache=False)
		refresh = cache.get_value(FX_REFRESH_KEY, use_local_cache=False)
		if refresh == "success" and snapshot:
			return snapshot
		if refresh != "failed":
			try:
				snapshot = fetch_exchange_rates()
				cache.set_value(FX_CACHE_KEY, snapshot)
				cache.set_value(FX_REFRESH_KEY, "success", expires_in_sec=21600)
				return snapshot
			except (requests.RequestException, ValueError, KeyError, TypeError):
				frappe.log_error(title="Parasan Home exchange rate update failed")
				cache.set_value(FX_REFRESH_KEY, "failed", expires_in_sec=300)
		if snapshot:
			return dict(
				snapshot, stale=True, warning=_("Exchange rate update failed. Showing last successful data.")
			)
		return {
			"labels": [],
			"datasets": [],
			"type": "line",
			"updated_at": None,
			"stale": True,
			"warning": _("Exchange rates are currently unavailable. Please try again later."),
		}
