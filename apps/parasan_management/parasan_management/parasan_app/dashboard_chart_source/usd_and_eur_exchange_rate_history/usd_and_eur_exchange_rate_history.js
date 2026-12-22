frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["USD and EUR Exchange Rate History"] = {
	method: "parasan_management.api.get_exchange_rates",
	filters: [],
};
