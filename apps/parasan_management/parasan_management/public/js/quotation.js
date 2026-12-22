frappe.ui.form.on("Quotation", {

    refresh(frm) {
        show_discount_status(frm);
        restrict_actions(frm);
    },

    after_save(frm) {
        show_discount_status(frm);
        restrict_actions(frm);
    },

    additional_discount_percentage(frm) {
        show_save_message(frm);
    },

    discount_amount(frm) {
        show_save_message(frm);
    },

    selling_price_list(frm) {
        show_save_message(frm);
    }

});


frappe.ui.form.on("Quotation Item", {

    rate(frm, cdt, cdn) {
        show_save_message(frm);
    },

    discount_percentage(frm, cdt, cdn) {
        show_save_message(frm);
    },

    qty(frm, cdt, cdn) {
        show_save_message(frm);
    },

    item_code(frm, cdt, cdn) {
        show_save_message(frm);
    }

});


function show_discount_status(frm) {

    if (frm.is_new() || frm.is_dirty()) {
        return;
    }

    if (frm.doc.workflow_state === "Approved") {

        frm.set_intro(
            "Quotation Approved",
            "green"
        );

    } else if (frm.doc.custom_director_approval_required) {

        frm.set_intro(
            `Director Approval Required.
            Effective Discount:
            ${frm.doc.custom_effective_discount_percentage}%`,
            "red"
        );

    } else {

        frm.set_intro(
            `Discount is within the permitted limit.
            Effective Discount:
            ${frm.doc.custom_effective_discount_percentage}%`,
            "green"
        );

    }
}


function show_save_message(frm) {

    if (frm.doc.docstatus === 0) {

        frm.set_intro(
            "Save the quotation to recalculate the discount",
            "orange"
        );

    }
}


function restrict_actions(frm) {

    if (
        frm.doc.custom_director_approval_required
        && (frm.doc.workflow_state !== "Approved" || frm.doc.docstatus !== 1)
    ) {

        frm.page.remove_menu_item(__("Print"));
        frm.page.remove_menu_item(__("Email"));

    }
}