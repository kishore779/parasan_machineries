const serviceVisitAPI = "parasan_management.parasan_app.doctype.machine_service_visit.machine_service_visit";

async function fetch_machine(frm) {
	if (!frm.doc.serial_no || !frm.doc.visit_date) {
		await frm.set_value({customer: null, item_code: null, machine_name: null, company: null,
			delivery_note: null, dispatch_date: null, warranty_expiry_date: null,
			warranty_status: null, visit_charge: 0});
		frm.dashboard.clear_headline();
		return;
	}
	const {serial_no, visit_date} = frm.doc;
	const {message} = await frappe.call({
		method: serviceVisitAPI + ".get_machine_details",
		args: {serial_no, visit_date}
	});
	if (frm.doc.serial_no !== serial_no || frm.doc.visit_date !== visit_date) return;
	await frm.set_value(message);
	show_warranty(frm);
	for (const row of frm.doc.parts_used || []) {
		await fetch_part(frm, row.doctype, row.name);
	}
}

function show_warranty(frm) {
	if (frm.doc.warranty_status) {
		frm.dashboard.set_headline_alert(
			__(frm.doc.warranty_status),
			frm.doc.warranty_status === "Under Warranty" ? "green" : "red"
		);
	}
}

async function fetch_part(frm, cdt, cdn) {
	const row = locals[cdt][cdn];
	if (!row.item_code) {
		await frappe.model.set_value(cdt, cdn, {item_name: null, rate: 0, amount: 0});
		return;
	}
	if (!frm.doc.serial_no || !frm.doc.visit_date) return;
	const args = {item_code: row.item_code, serial_no: frm.doc.serial_no,
		visit_date: frm.doc.visit_date, qty: row.qty};
	const {message} = await frappe.call({method: serviceVisitAPI + ".get_part_details", args});
	if (row.item_code !== args.item_code || row.qty !== args.qty ||
		frm.doc.serial_no !== args.serial_no || frm.doc.visit_date !== args.visit_date) return;
	await frappe.model.set_value(cdt, cdn, {
		item_name: message.item_name, rate: message.rate,
		amount: flt(row.qty * message.rate, precision("amount", row))
	});
}

frappe.ui.form.on("Machine Service Visit", {
	setup(frm) {
		frm.set_query("serial_no", () => ({filters: {status: "Delivered"}}));
		frm.set_query("employee", () => ({filters: {status: "Active", company: frm.doc.company}}));
		frm.set_query("item_code", "parts_used", () => ({filters: {is_stock_item: 1, disabled: 0}}));
		frm.set_query("warehouse", "parts_used", () => ({
			filters: {company: frm.doc.company, is_group: 0, disabled: 0}
		}));
	},
	refresh(frm) {
		show_warranty(frm);
		if (frm.doc.status === "Closed") {
			frm.disable_save();
			frm.set_read_only();
			for (const [field, doctype] of [["stock_entry", "Stock Entry"], ["sales_invoice", "Sales Invoice"]]) {
				if (frm.doc[field]) {
					frm.add_custom_button(__(doctype), () => frappe.set_route("Form", doctype, frm.doc[field]));
				}
			}
		}
	},
	serial_no: fetch_machine,
	visit_date: fetch_machine,
	async pincode(frm) {
		const pincode = frm.doc.pincode;
		if (!pincode) {
			await frm.set_value("pincode_lookup_status", "");
			return;
		}
		try {
			const {message} = await frappe.call({method: serviceVisitAPI + ".lookup_pincode", args: {pincode}});
			if (frm.doc.pincode !== pincode) return;
			await frm.set_value("pincode_lookup_status", message.status || message.warning || "");
			if (message.warning) {
				frappe.show_alert({message: message.warning, indicator: "orange"});
			} else {
				await frm.set_value({district: message.district, state: message.state});
			}
		} catch {
			await frm.set_value("pincode_lookup_status", __("Lookup failed: postal service unavailable. Enter district and state manually."));
			frappe.show_alert({message: __("PIN lookup unavailable. Enter district and state manually."), indicator: "orange"});
		}
	}
});

frappe.ui.form.on("Machine Service Part", {
	item_code: fetch_part,
	qty: fetch_part
});
