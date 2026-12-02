frappe.query_reports["Launch Readiness"] = {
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
			fieldname: "on_date",
			label: __("Go-live date"),
			fieldtype: "Date",
			default: frappe.datetime.get_today(),
			reqd: 1,
		},
	],
	formatter(value, row, column, data, default_formatter) {
		value = default_formatter(value, row, column, data);
		if (column.fieldname === "status" && data) {
			const colours = { Pass: "green", Warning: "orange", Blocker: "red" };
			value = `<span class="indicator-pill ${colours[data.status] || "gray"}">${
				data.status
			}</span>`;
		}
		return value;
	},
};
