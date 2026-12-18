// A party's ledger, one section per fiscal year, with opening and closing balances.
// One year shows in the usual report grid; several years show as one table per year.

function current_fiscal_year() {
	return erpnext.utils.get_fiscal_year(frappe.datetime.get_today()) || "";
}

// Leaving one year blank means the same year as the other.
function copy_fiscal_year(report, changed, other) {
	const value = report.get_filter_value(changed);
	if (!value && report.get_filter_value(other)) {
		report.set_filter_value(changed, report.get_filter_value(other));
	} else if (value && !report.get_filter_value(other)) {
		report.set_filter_value(other, value);
	} else {
		report.refresh();
	}
}

const YEAR_COLUMNS = [
	["posting_date", __("Date"), "Date"],
	["bs_date", __("Date (BS)"), "Data"],
	["voucher_no", __("Our Voucher"), "Link"],
	["ref", __("Bill No / Bank Ref"), "Data"],
	["bill_date", __("Bill Date"), "Date"],
	["particulars", __("Particulars"), "Data"],
	["debit", __("Debit"), "Currency"],
	["credit", __("Credit"), "Currency"],
	["balance", __("Balance"), "Currency"],
	["dr_cr", __("Dr / Cr"), "Data"],
];

const YEAR_NOWRAP = ["posting_date", "bs_date", "voucher_no", "bill_date", "debit", "credit", "balance"];

function year_cell(row, [fieldname, , fieldtype]) {
	const value = row[fieldname];
	if (fieldname === "voucher_no" && value) {
		const url = frappe.utils.get_form_link(row.voucher_type, value);
		return `<a href="${url}">${frappe.utils.escape_html(value)}</a>`;
	}
	if (fieldtype === "Currency") {
		const shown = row.is_opening || row.is_closing ? fieldname === "balance" : true;
		return shown && (value || row.is_total || fieldname === "balance") ? format_number(value || 0, null, 2) : "";
	}
	if (fieldtype === "Date") return value ? frappe.datetime.str_to_user(value) : "";
	return frappe.utils.escape_html(value || "");
}

function render_year_tables(report) {
	const wrapper = report.$report;
	wrapper.siblings(".pl-fy-years").remove();
	const rows = report.data || [];
	if (rows.filter((row) => row.is_heading).length < 2) return;

	const sections = [];
	for (const row of rows) {
		if (row.is_heading) sections.push({ heading: row.particulars, rows: [] });
		else if (row.particulars && sections.length) sections[sections.length - 1].rows.push(row);
	}

	const head = YEAR_COLUMNS.map(
		([, label, fieldtype]) => `<th class="${fieldtype === "Currency" ? "text-right" : ""}">${label}</th>`
	).join("");
	const html = sections
		.map((section) => {
			const body = section.rows
				.map((row) => {
					const strong = row.is_opening || row.is_total || row.is_closing;
					const cells = YEAR_COLUMNS.map(
						(column) =>
							`<td class="${YEAR_NOWRAP.includes(column[0]) ? "text-nowrap " : ""}${
								column[2] === "Currency" ? "text-right" : ""
							}">${year_cell(
								row,
								column
							)}</td>`
					).join("");
					return `<tr class="${row.is_opening ? "pl-fy-opening" : ""}" style="${
						strong ? "font-weight:600;" : ""
					}">${cells}</tr>`;
				})
				.join("");
			return `<div class="pl-fy-year">
				<h5 class="pl-fy-year-title">${frappe.utils.escape_html(section.heading)}</h5>
				<div class="table-responsive">
					<table class="table table-bordered table-sm">
						<thead><tr>${head}</tr></thead>
						<tbody>${body}</tbody>
					</table>
				</div>
			</div>`;
		})
		.join("");

	wrapper.hide();
	$(`<div class="pl-fy-years">
		<style>
			.pl-fy-years { padding: var(--padding-md); }
			.pl-fy-year + .pl-fy-year { margin-top: var(--margin-xl); }
			.pl-fy-year-title { color: var(--primary); font-weight: 600; margin-bottom: var(--margin-sm); }
			.pl-fy-years table { font-size: var(--text-sm); margin-bottom: 0; background: var(--card-bg); }
			.pl-fy-years th { background: var(--subtle-fg); white-space: nowrap; }
			.pl-fy-years tr.pl-fy-opening td { background: var(--subtle-accent); }
		</style>
		${html}
	</div>`).insertAfter(wrapper);
}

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
			default: current_fiscal_year(),
			on_change: (report) => copy_fiscal_year(report, "from_fiscal_year", "to_fiscal_year"),
		},
		{
			fieldname: "to_fiscal_year",
			label: __("To Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			default: current_fiscal_year(),
			description: __("Pick a later year to see several years, each in its own table"),
			on_change: (report) => copy_fiscal_year(report, "to_fiscal_year", "from_fiscal_year"),
		},
		{
			fieldname: "show_items",
			label: __("Show Item Names on Bills"),
			fieldtype: "Check",
			default: 0,
		},
	],

	onload(report) {
		// A saved or linked filter may leave both years blank: show the current year.
		const year = current_fiscal_year();
		if (year && !report.get_filter_value("from_fiscal_year") && !report.get_filter_value("to_fiscal_year")) {
			report.set_filter_value({ from_fiscal_year: year, to_fiscal_year: year });
		}
	},

	after_refresh(report) {
		render_year_tables(report);
	},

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
