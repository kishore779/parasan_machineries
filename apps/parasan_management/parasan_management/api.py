import math

import frappe
import requests
from erpnext import get_default_company
from erpnext.accounts.utils import get_fiscal_year
from frappe import _
from frappe.desk.query_report import get_report_doc, run
from frappe.model import get_permitted_fields
from frappe.permissions import get_user_permissions
from frappe.query_builder.functions import Sum
from frappe.utils import add_days, flt, get_first_day, get_last_day, getdate, now_datetime, today

from parasan_management.integration_log import log_api_request

FX_CACHE_KEY = "parasan_home_exchange_rates"
FX_REFRESH_KEY = "parasan_home_exchange_refresh"
MONTHLY_SALES_ROLES = {"Sales User", "Parasan Stores", "Parasan Production"}


def dashboard_company(company=None):
	company = company or get_default_company()
	allowed = frappe.get_list("Company", filters={"default_currency": "INR"}, pluck="name", limit=0)
	if not company and len(allowed) == 1:
		company = allowed[0]
	if not company or company not in allowed:
		frappe.throw(_("Select an accessible INR company."), frappe.PermissionError)
	return company


def permitted_names(doctype, filters=None, fields=()):
	"""Apply Frappe's role and document permissions before querying totals."""
	frappe.has_permission(doctype, "read", throw=True)
	if not set(fields).issubset(get_permitted_fields(doctype)):
		frappe.throw(_("You do not have access to the requested dashboard fields."), frappe.PermissionError)
	return tuple(frappe.get_list(doctype, filters=filters, pluck="name", limit=0)) or ("",)


def sales_total(company, start, end, *, company_summary=False):
	invoice = frappe.qb.DocType("Sales Invoice")
	query = (
		frappe.qb.from_(invoice)
		.select(Sum(invoice.base_net_total))
		.where(
			(invoice.company == company)
			& (invoice.docstatus == 1)
			& ((invoice.is_opening != "Yes") | invoice.is_opening.isnull())
			& invoice.posting_date.between(start, end)
		)
	)
	if not company_summary:
		invoices = permitted_names("Sales Invoice", {"company": company}, ("base_net_total",))
		query = query.where(invoice.name.isin(invoices))
	return flt(query.run()[0][0])


def bank_balance(company, accounts):
	entries = permitted_names("GL Entry", {"company": company, "account": ["in", accounts]}, ("debit", "credit"))
	return flt(frappe.db.sql(
		"""
		SELECT IFNULL(SUM(debit - credit), 0)
		FROM `tabGL Entry`
		WHERE company = %s AND is_cancelled = 0
		  AND posting_date <= %s AND account IN %s AND name IN %s
		""",
		(company, today(), tuple(accounts), entries),
	)[0][0])


def report_rows(report, filters):
	return [
		row for row in run(report, filters=filters, ignore_prepared_report=True,
			are_default_filters=False)["result"] if isinstance(row, dict)
	]


def stock_value(company):
	get_report_doc("Stock Balance")
	warehouses = permitted_names("Warehouse", {"company": company, "is_group": 0})
	items = permitted_names("Item")
	# Bin is the current stock balance. Use the dated report if future stock entries exist.
	if frappe.db.exists("Stock Ledger Entry", {"company": company, "posting_date": [">", today()], "is_cancelled": 0}):
		rows = report_rows("Stock Balance", {"company": company, "from_date": today(), "to_date": today()})
		return sum(flt(row.get("bal_val")) for row in rows
			if row.get("warehouse") in warehouses and row.get("item_code") in items)
	return flt(frappe.db.sql(
		"""
		SELECT IFNULL(SUM(stock_value), 0)
		FROM `tabBin`
		WHERE company = %s AND warehouse IN %s AND item_code IN %s
		""",
		(company, warehouses, items),
	)[0][0])


def outstanding(company, report, party_type):
	get_report_doc(report)
	# Use the standard report when additional user permissions restrict ledger data.
	if set(get_user_permissions(frappe.session.user)) - {"Company", "Employee"}:
		rows = report_rows(report, {"company": company, "report_date": today(), "party_type": party_type})
		return sum(flt(row.get("outstanding")) for row in rows
			if row.get("party") and row.get("voucher_no"))
	account_type = "Receivable" if party_type == "Customer" else "Payable"
	return flt(frappe.db.sql(
		"""
		SELECT IFNULL(SUM(amount), 0)
		FROM `tabPayment Ledger Entry`
		WHERE company = %s AND account_type = %s AND party_type = %s
		  AND posting_date <= %s AND delinked = 0
		""",
		(company, account_type, party_type, today()),
	)[0][0])


def low_stock(company):
	frappe.has_permission("Bin", "read", throw=True)
	warehouses = permitted_names("Warehouse", {"company": company, "disabled": 0})
	items = permitted_names("Item", {"disabled": 0, "is_stock_item": 1})
	bins = permitted_names("Bin", {"warehouse": ["in", warehouses]}, ("projected_qty",))
	# Group warehouses include all their permitted leaf warehouses.
	# Variants inherit their template's reorder rows when they have none of their own.
	return sorted(frappe.db.sql(
		"""
		SELECT DISTINCT item_code FROM (
			SELECT i.name AS item_code
			FROM `tabItem` i
			JOIN `tabItem Reorder` ir ON ir.parent = (
				CASE WHEN EXISTS (
					SELECT 1 FROM `tabItem Reorder` own WHERE own.parent = i.name
				) THEN i.name ELSE i.variant_of END
			)
			JOIN `tabWarehouse` target ON target.name = COALESCE(NULLIF(ir.warehouse_group, ''), ir.warehouse)
			LEFT JOIN `tabWarehouse` leaf ON leaf.lft >= target.lft AND leaf.rgt <= target.rgt
				AND leaf.is_group = 0 AND leaf.name IN %s
			LEFT JOIN `tabBin` b ON b.item_code = i.name AND b.warehouse = leaf.name AND b.name IN %s
			WHERE i.name IN %s AND target.name IN %s AND ir.warehouse IN %s
			  AND (i.end_of_life IS NULL OR i.end_of_life > %s OR i.end_of_life = '0000-00-00')
			  AND ir.warehouse_reorder_level > 0
			GROUP BY i.name, ir.name, ir.warehouse_reorder_level
			HAVING IFNULL(SUM(b.projected_qty), 0) <= ir.warehouse_reorder_level
		) low_items
		""",
		(warehouses, bins, items, warehouses, warehouses, today()),
		pluck=True,
	))


@frappe.whitelist()
def get_dashboard_card(filters=None):
	filters = frappe._dict(frappe.parse_json(filters) or {})
	company = dashboard_company(filters.company)
	metric = filters.metric
	base = {"company": company}
	route_options = dict(base)
	currency = metric in ("sales", "previous_sales", "total_sales", "bank", "stock", "receivable", "payable")
	if metric in ("sales", "previous_sales"):
		month = today() if metric == "sales" else add_days(get_first_day(today()), -1)
		start, end = get_first_day(month), get_last_day(month)
		# These roles can see the current company total without invoice drill-down.
		company_summary = (
			metric == "sales"
			and not frappe.has_permission("Sales Invoice", "read")
			and bool(MONTHLY_SALES_ROLES.intersection(frappe.get_roles()))
		)
		value = sales_total(company, start, end, company_summary=company_summary)
		if company_summary:
			route, route_options = None, {}
		else:
			route_options.update(docstatus=1, is_opening="No", posting_date=["between", [str(start), str(end)]])
			route = ["List", "Sales Invoice"]
	elif metric == "total_sales":
		invoices = permitted_names("Sales Invoice", {"company": company}, ("base_net_total",))
		value = flt(frappe.db.sql(
			"""
			SELECT IFNULL(SUM(base_net_total), 0)
			FROM `tabSales Invoice`
			WHERE company = %s AND docstatus = 1 AND IFNULL(is_opening, 'No') != 'Yes'
			  AND posting_date <= %s AND name IN %s
			""",
			(company, today(), invoices),
		)[0][0])
		route_options.update(docstatus=1, is_opening="No", posting_date=["<=", today()])
		route = ["List", "Sales Invoice"]
	elif metric == "bank":
		frappe.has_permission("GL Entry", "read", throw=True)
		accounts = frappe.get_list(
			"Account",
			filters={"company": company, "account_type": "Bank", "is_group": 0},
			pluck="name",
			limit=0,
		)
		value = bank_balance(company, accounts) if accounts else 0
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
			docstatus=1, per_delivered=["<", 100], status=["not in", ["Closed", "Completed", "Cancelled"]]
		)
		orders = permitted_names("Sales Order", base)
		value = frappe.db.sql(
			"""
			SELECT COUNT(*) FROM `tabSales Order`
			WHERE company = %s AND docstatus = 1
			  AND status NOT IN ('Closed', 'Completed', 'Cancelled')
			  AND IFNULL(per_delivered, 0) < 100 AND name IN %s
			""",
			(company, orders),
		)[0][0]
		route = ["List", "Sales Order"]
	elif metric == "visits":
		route_options.update(
			visit_date=["between", [str(get_first_day(today())), str(get_last_day(today()))]]
		)
		visits = permitted_names("Machine Service Visit", base)
		value = frappe.db.sql(
			"""
			SELECT COUNT(*) FROM `tabMachine Service Visit`
			WHERE company = %s AND visit_date BETWEEN %s AND %s AND name IN %s
			""",
			(company, get_first_day(today()), get_last_day(today()), visits),
		)[0][0]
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
	invoices = permitted_names("Sales Invoice", {"company": company}, ("base_net_total",))
	rows = frappe.db.sql(
		"""
		SELECT DATE_FORMAT(posting_date, '%%Y-%%m') AS month, SUM(base_net_total) AS total
		FROM `tabSales Invoice`
		WHERE company = %s AND docstatus = 1 AND IFNULL(is_opening, 'No') != 'Yes' AND name IN %s
		  AND posting_date BETWEEN %s AND %s
		GROUP BY DATE_FORMAT(posting_date, '%%Y-%%m')
		ORDER BY month
		""",
		(company, invoices, start, end),
		as_dict=True,
	)
	monthly_totals = {row.month: flt(row.total) for row in rows}
	labels, values = [], []
	while start <= end:
		labels.append(start.strftime("%b %Y"))
		values.append(monthly_totals.get(start.strftime("%Y-%m"), 0))
		start = getdate(add_days(get_last_day(start), 1))
	return {"labels": labels, "datasets": [{"name": _("Net Sales (INR)"), "values": values}], "type": "bar"}


def fetch_exchange_rates():
	end_date = today()
	start_date = add_days(end_date, -29)
	url = f"https://api.frankfurter.dev/v1/{start_date}..{end_date}"
	params = {"base": "INR", "symbols": "USD,EUR"}
	response = None
	result = None

	try:
		response = requests.get(url, params=params, timeout=5)
		response.raise_for_status()
		result = response.json()
		rates = result["rates"]
		dates = sorted(
			day for day, rate in rates.items()
			if all(math.isfinite(rate[currency]) and rate[currency] > 0 for currency in ("USD", "EUR"))
		)
		if not dates:
			raise ValueError("No valid Frankfurter rates")
		usd = [round(1 / rates[day]["USD"], 2) for day in dates]
		eur = [round(1 / rates[day]["EUR"], 2) for day in dates]
	except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
		log_api_request(
			"Parasan Exchange Rate Lookup", url, params, response=response, result=result,
			error=str(exc) or type(exc).__name__,
		)
		raise

	log_api_request("Parasan Exchange Rate Lookup", url, params, response=response, result=result)
	return {
		"labels": dates,
		"datasets": [
			{"name": "USD / INR", "values": usd},
			{"name": "EUR / INR", "values": eur},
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


@frappe.whitelist()
def get_dashboard_data(company=None):
	"""Return the dashboard KPIs and chart data for the selected company."""
	company = dashboard_company(company)
	metrics = {
		"sales_this_month": "sales",
		"total_sales": "total_sales",
		"previous_month_sales": "previous_sales",
		"money_to_collect": "receivable",
		"money_to_pay": "payable",
		"bank_balance": "bank",
		"stock_value": "stock",
		"low_stock_count": "low_stock",
		"pending_dispatch_orders": "dispatch",
		"service_visits_this_month": "visits",
	}
	kpis = {}
	for key, metric in metrics.items():
		kpis[key] = get_dashboard_card({"company": company, "metric": metric})["value"]

	sales = get_monthly_sales({"company": company})
	monthly_sales = [
		{"month": month, "total": value}
		for month, value in zip(sales["labels"], sales["datasets"][0]["values"])
	]

	exchange = get_exchange_rates()
	datasets = exchange["datasets"]
	fx_rates = {
		"ok": bool(datasets),
		"dates": exchange["labels"],
		"usd": datasets[0]["values"] if datasets else [],
		"eur": datasets[1]["values"] if datasets else [],
		"stale": exchange["stale"],
		"error": exchange["warning"],
	}
	return {"kpis": kpis, "monthly_sales": monthly_sales, "fx_rates": fx_rates}
