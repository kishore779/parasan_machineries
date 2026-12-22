frappe.query_reports["Reverse Charge Register"] = {
	filters: [
		{fieldname: "from_date", label: __("From Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_start()},
		{fieldname: "to_date", label: __("To Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.month_end()},
		{fieldname: "company", label: __("Company"), fieldtype: "Link", options: "Company"},
		{fieldname: "supplier", label: __("Supplier"), fieldtype: "Link", options: "Supplier"},
		{fieldname: "as_of_date", label: __("As Of Date"), fieldtype: "Date", reqd: 1, default: frappe.datetime.get_today()}
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data || !["status", "days_remaining", "due_date"].includes(column.fieldname)) return value;
		if (data.status === "Not Applicable" && column.fieldname !== "status") return __("Not Applicable");
		let color;
		if (["Completed", "Completed late"].includes(data.status)) color = "green";
		else if (data.status === "Overdue") color = "red";
		else if (data.status === "Pending" && data.days_remaining <= 7) color = "orange";
		return color ? `<span style="color:${color};font-weight:600">${value}</span>` : value;
	}
};
