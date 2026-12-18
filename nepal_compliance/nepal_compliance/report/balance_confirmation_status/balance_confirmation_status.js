// Who has returned a signed balance confirmation for the year, and who has not.
(() => {
	const BCL_METHOD =
		"nepal_compliance.nepal_compliance.doctype.balance_confirmation_letter.balance_confirmation_letter";
	const COLOURS = {
		"No Letter": "red",
		Draft: "red",
		"No Reply": "yellow",
		Sent: "blue",
		Disputed: "orange",
		Confirmed: "green",
		"Below Limit": "gray",
	};

	// the audit confirms the year that has closed, so start on last fiscal year
	function prefill_fiscal_year(report) {
		const company = report.get_filter_value("company");
		if (!company) return;
		frappe
			.xcall(`${BCL_METHOD}.get_default_fiscal_year`, { company })
			.then((fiscal_year) => fiscal_year && report.set_filter_value("fiscal_year", fiscal_year));
	}

	frappe.query_reports["Balance Confirmation Status"] = {
		filters: [
			{
				fieldname: "company",
				label: __("Company"),
				fieldtype: "Link",
				options: "Company",
				reqd: 1,
				default: frappe.defaults.get_user_default("Company"),
				on_change: (report) => prefill_fiscal_year(report),
			},
			{
				fieldname: "fiscal_year",
				label: __("Fiscal Year"),
				fieldtype: "Link",
				options: "Fiscal Year",
				reqd: 1,
			},
			{
				fieldname: "party_type",
				label: __("Party Type"),
				fieldtype: "Select",
				options: "\nCustomer\nSupplier",
				description: __("Empty shows both."),
			},
			{
				fieldname: "threshold",
				label: __("Sales / Purchases Above (VAT incl.)"),
				fieldtype: "Currency",
				description: __("Empty uses the limit in Nepal Compliance Settings."),
			},
			{
				fieldname: "all_parties",
				label: __("Show All Parties"),
				fieldtype: "Check",
				description: __("Also list parties below the limit, and parties with only a balance."),
			},
			{
				fieldname: "signed_copy",
				label: __("Signed Copy"),
				fieldtype: "Select",
				options: "\nReceived\nNot Received",
			},
		],

		onload(report) {
			prefill_fiscal_year(report);
			frappe.xcall(`${BCL_METHOD}.get_threshold`).then((limit) => {
				if (!report.get_filter_value("threshold")) report.set_filter_value("threshold", limit);
			});
			report.page.add_inner_button(__("Create Missing Letters"), () => {
				const { company, fiscal_year, party_type, threshold } = report.get_filter_values();
				if (!company || !fiscal_year) return;
				frappe.confirm(
					__("Draft a letter for every {0} above the threshold that has none for {1}?", [
						party_type ? __(party_type).toLowerCase() : __("customer and supplier"),
						fiscal_year,
					]),
					() =>
						frappe
							.call({
								method: `${BCL_METHOD}.make_letters_above_threshold`,
								args: { company, fiscal_year, party_type, threshold },
								freeze: true,
								freeze_message: __("Calculating figures for each party..."),
							})
							.then(({ message }) => {
								frappe.show_alert({
									message: __("{0} draft letters created.", [message.created.length]),
									indicator: "green",
								});
								report.refresh();
							})
				);
			});
		},

		formatter(value, row, column, data, default_formatter) {
			if (column.fieldname === "status" && data && data.status) {
				const colour = COLOURS[data.status] || "grey";
				return `<span class="indicator-pill ${colour}">${frappe.utils.escape_html(__(data.status))}</span>`;
			}
			if (column.fieldname === "signed_copy" && data && data.signed_copy) {
				const url = frappe.utils.escape_html(data.signed_copy);
				return `<a href="${url}" target="_blank" rel="noopener">${__("View")}</a>`;
			}
			return default_formatter(value, row, column, data);
		},
	};
})();
