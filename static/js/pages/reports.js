"use strict";

NV.page(async () => {
  const { h, panel } = NV;
  const sites = (await NV.all("sites/")).map((s) => [s.id, s.name]);
  const REPORTS = [["inventory", "Device inventory"], ["monitoring", "Monitoring"], ["availability", "Availability"],
    ["incidents", "Incidents"], ["maintenance", "Maintenance"], ["interventions", "Interventions"],
    ["sites", "Site performance"]];
  const STATUSES = {
    inventory: NV.DEVICE_STATUSES, monitoring: NV.DEVICE_STATUSES, availability: NV.DEVICE_STATUSES,
    incidents: NV.INCIDENT_STATUSES, maintenance: NV.MAINTENANCE_STATUSES,
    interventions: [["resolved", "Problem resolved"], ["partial", "Partially resolved"],
      ["unresolved", "Not resolved"], ["escalated", "Escalated"]],
    sites: [],
  };

  const select = (label, options, blank) => {
    const node = h("select", { class: "form-select", "aria-label": label },
      blank ? h("option", { value: "" }, `${label}: all`) : null,
      options.map(([k, text]) => h("option", { value: k }, text)));
    return node;
  };
  const iso = (offset) => new Intl.DateTimeFormat("sv-SE", { timeZone: document.body.dataset.timeZone })
    .format(new Date(Date.now() - offset * 86400000));

  const type = select("Report", REPORTS);
  const from = h("input", { type: "date", class: "form-control w-auto", "aria-label": "From date", value: iso(29) });
  const to = h("input", { type: "date", class: "form-control w-auto", "aria-label": "To date", value: iso(0) });
  const site = select("Site", sites, true);
  const category = select("Category", NV.CATEGORIES, true);
  let statusSelect = select("Status", STATUSES.inventory, true);
  const source = select("Monitoring source", [["simulated", "Simulated data"], ["snmp", "SNMP data"]]);
  const output = h("div", {});
  const heading = h("p", { class: "subtitle" });

  const params = () => ({ date_from: from.value, date_to: to.value, site: site.value,
    category: category.value, status: statusSelect.value, source: source.value });

  async function run() {
    output.replaceChildren(panel(null, NV.state("Building report…")));
    try {
      const data = await NV.api(`reports/${type.value}/`, { params: params() });
      NV.setTitle(`${data.title} report`);
      heading.textContent = `${data.date_from} to ${data.date_to} · ${data.total} row(s)` +
        (data.truncated ? " · showing the first 1000, export CSV for all" : "");
      output.replaceChildren(
        data.note ? h("div", { class: "alert alert-warning py-2" }, data.note) : "",
        panel(null, NV.simpleTable(data.columns, data.rows.map((row) => row.map((c) => (c === "" ? "—" : c))),
          "No records match this period and these filters.")));
    } catch (error) {
      const detail = Object.values(error.data || {}).flat().join(" ");
      output.replaceChildren(panel(null, NV.state(detail || error.message, "error")));
    }
  }

  type.addEventListener("change", () => {
    const next = select("Status", STATUSES[type.value], true);
    next.addEventListener("change", run);
    statusSelect.replaceWith(next);
    statusSelect = next;
    statusSelect.hidden = type.value === "sites";
    run();
  });
  for (const node of [from, to, site, category, statusSelect, source]) node.addEventListener("change", run);

  NV.setActions(
    NV.button("Export CSV", () => window.location.assign(
      `/api/v1/reports/${type.value}/${NV.query({ ...params(), export: "csv" })}`), "btn-primary"),
    NV.button("Print", () => window.print()));
  NV.render(panel(null, h("div", { class: "toolbar" }, type, from, to, site, category, statusSelect, source)),
    heading, output);
  await run();
});
