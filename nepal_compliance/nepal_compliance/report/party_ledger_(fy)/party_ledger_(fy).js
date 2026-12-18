// A party's ledger, one section per fiscal year, with opening and closing balances.
frappe.query_reports["Party Ledger (FY)"] = {
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{
			fieldname: "party_type",
			label: __("Party Type"),
			fieldtype: "Select",
			options: ["Supplier", "Customer"],
			default: "Supplier",
			reqd: 1,
			on_change: (report) => {
				report.set_filter_value("party", "");
			},
		},
		{
			fieldname: "party",
			label: __("Party"),
			fieldtype: "Dynamic Link",
			options: "party_type",
			// Frappe's Dynamic Link reads its doctype from an <input>, and Party Type is a
			// <select>, so without this the field finds no doctype and offers nothing.
			get_options: () => frappe.query_report.get_filter_value("party_type"),
			reqd: 1,
		},
		{
			fieldname: "from_fiscal_year",
			label: __("From Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			description: __("Blank: from the party's first entry"),
		},
		{
			fieldname: "to_fiscal_year",
			label: __("To Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			description: __("Blank: up to today"),
		},
		{
			fieldname: "show_items",
			label: __("Show Item Names on Bills"),
			fieldtype: "Check",
			default: 0,
		},
	],

	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (!data) return value;
		if (data.is_heading && column.fieldname === "particulars") {
			return `<span style="font-weight:600;color:var(--primary)">${value}</span>`;
		}
		if (data.bold) value = `<b>${value}</b>`;
		return value;
	},
};
