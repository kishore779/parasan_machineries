// Copyright (c) 2026, kishore and contributors
// For license information, please see license.txt

frappe.ui.form.on("Cars", {
	refresh(frm) {

        if (frm.is_new()){
            return;
        }

        if (frm.doc.status == "Available") {
            frm.add_custom_button(__('Reserve Vehicle'), function() {
                frappe.new_doc("Vehicle Booking",{
                    "car": frm.doc.name,
                    "customer": frm.doc.customer,
                    "booking_date": frappe.datetime.get_today()
                })
            });
        }
	},
});
