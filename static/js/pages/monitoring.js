"use strict";

NV.page(async () => {
  const { h, link, status, when } = NV;
  NV.setTitle("Monitoring", "Latest status of every monitored device. Open one for its history.");
  const table = NV.dataTable({
    url: "devices/",
    params: { is_active: true },
    ordering: "current_status",
    filters: [
      { name: "search", type: "search", label: "Search devices…" },
      { name: "status", label: "Status", options: NV.DEVICE_STATUSES },
      { name: "provider", label: "Source", options: [["simulated", "Simulated"], ["snmp", "SNMP"]] },
    ],
    columns: [
      { label: "Device", sort: "name", render: (d) => h("div", {},
        link(`/devices/${d.id}/monitoring/`, d.name), h("span", { class: "sub mono" }, d.management_ip)) },
      { label: "Site", sort: "site__name", render: (d) => d.site_name },
      { label: "Status", sort: "current_status", render: (d) => status(d.status) },
      { label: "Source", render: (d) => (d.monitoring_enabled ? NV.sourceTag(d.provider) : "Disabled") },
      { label: "Last successful check", sort: "last_success_at", render: (d) => when(d.last_success_at) },
    ],
  });
  NV.setActions(NV.button("Refresh", table.reload));
  NV.render(table.element);
  setInterval(table.reload, 30000);
});
