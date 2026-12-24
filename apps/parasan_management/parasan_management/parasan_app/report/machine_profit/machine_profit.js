frappe.query_reports["Machine Profit"] = {
	filters: [
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start()},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end()},
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company"},
		{fieldname: "customer", label: __("Customer"), fieldtype: "Link", options: "Customer"},
		{fieldname: "machine", label: __("Machine"), fieldtype: "Link", options: "Item",
			get_query: () => ({filters: {name: ["in", ["FG-MIX-100", "FG-CNV-030"]]}})}
	],
	tree: true,
	initial_depth: 0
};
