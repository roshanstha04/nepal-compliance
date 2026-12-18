const BCL_METHOD = "nepal_compliance.nepal_compliance.doctype.balance_confirmation_letter.balance_confirmation_letter";

frappe.listview_settings["Balance Confirmation Letter"] = {
	add_fields: ["status", "letter_date", "reply_within_days"],

	get_indicator(doc) {
		const colours = { Draft: "red", Confirmed: "green", Disputed: "orange", Cancelled: "grey" };
		if (doc.status === "Sent") {
			const due = frappe.datetime.add_days(doc.letter_date, doc.reply_within_days || 15);
			if (due < frappe.datetime.get_today()) {
				return [__("No Reply"), "yellow", "status,=,Sent"];
			}
			return [__("Sent"), "blue", "status,=,Sent"];
		}
		return [__(doc.status), colours[doc.status] || "grey", `status,=,${doc.status}`];
	},

	onload(listview) {
		listview.page.add_inner_button(__("Create Letters"), () =>
			make_letters_dialog(listview)
		);
		listview.page.add_inner_button(__("Status Report"), () =>
			frappe.set_route("query-report", "Balance Confirmation Status")
		);
	},
};

function make_letters_dialog(listview) {
	let dialog;
	// the audit confirms the year that has closed, so offer last fiscal year
	const prefill_fiscal_year = () => {
		const company = dialog && dialog.get_value("company");
		if (!company) return;
		frappe
			.xcall(`${BCL_METHOD}.get_default_fiscal_year`, { company })
			.then((fiscal_year) => dialog.set_value("fiscal_year", fiscal_year));
	};
	dialog = new frappe.ui.Dialog({
		title: __("Draft Letters for Customers and Suppliers"),
		fields: [
			{
				fieldname: "company",
				fieldtype: "Link",
				options: "Company",
				label: __("Company"),
				reqd: 1,
				default: frappe.defaults.get_user_default("Company"),
				onchange: prefill_fiscal_year,
			},
			{
				fieldname: "fiscal_year",
				fieldtype: "Link",
				options: "Fiscal Year",
				label: __("Fiscal Year"),
				reqd: 1,
				description: __("The year being confirmed; defaults to last fiscal year."),
			},
			{
				fieldname: "party_type",
				fieldtype: "Select",
				label: __("Party Type"),
				options: "\nCustomer\nSupplier",
				description: __("Empty drafts both. A customer that is also a supplier gets one letter."),
				onchange: () => dialog && dialog.set_value("parties", []),
			},
			{
				fieldname: "parties",
				fieldtype: "MultiSelectList",
				label: __("Parties"),
				depends_on: "eval:doc.party_type",
				description: __("Only these parties, whatever their turnover. Leave empty to draft for everyone above the limit."),
				get_data: (txt) => {
					const party_type = dialog && dialog.get_value("party_type");
					return party_type ? frappe.db.get_link_options(party_type, txt) : [];
				},
			},
			{
				fieldname: "threshold",
				fieldtype: "Currency",
				label: __("Sales / Purchases Above (VAT incl.)"),
				depends_on: "eval:!(doc.parties && doc.parties.length)",
				description: __("Default from Nepal Compliance Settings."),
			},
			{
				fieldname: "letter_date",
				fieldtype: "Date",
				label: __("Letter Date"),
				default: frappe.datetime.get_today(),
			},
			{
				fieldname: "letter_head",
				fieldtype: "Link",
				options: "Letter Head",
				label: __("Letter Head"),
				description: __("Leave empty for the company's default letter head."),
			},
		],
		primary_action_label: __("Create Drafts"),
		primary_action(values) {
			const chosen = (values.party_type && values.parties) || [];
			if (!chosen.length && !values.threshold) {
				frappe.msgprint(__("Choose parties, or enter the Sales / Purchases Above amount."));
				return;
			}
			values.parties = chosen.length ? JSON.stringify(chosen) : null;
			dialog.hide();
			frappe
				.call({
					method: `${BCL_METHOD}.make_letters_above_threshold`,
					args: values,
					freeze: true,
					freeze_message: __("Calculating figures for each party..."),
				})
				.then(({ message }) => {
					frappe.msgprint(
						__("{0} draft letters created. {1} parties already had a letter for that year.", [
							message.created.length,
							message.existing.length,
						])
					);
					listview.refresh();
				});
		},
	});
	dialog.show();
	prefill_fiscal_year();
	frappe.xcall(`${BCL_METHOD}.get_threshold`).then((limit) => dialog.set_value("threshold", limit));
}
