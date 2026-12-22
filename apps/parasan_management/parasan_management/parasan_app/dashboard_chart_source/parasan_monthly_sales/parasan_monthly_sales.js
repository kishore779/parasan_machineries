frappe.provide("frappe.dashboards.chart_sources");

frappe.dashboards.chart_sources["Parasan Monthly Sales"] = {
	method: "parasan_management.api.get_monthly_sales",
	filters: [{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company", default: frappe.defaults.get_user_default("Company")}],
};
