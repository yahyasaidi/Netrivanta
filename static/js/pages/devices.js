"use strict";

NV.page(async () => {
  const { h, link, status, when } = NV;
  const sites = (await NV.all("sites/")).map((s) => [s.id, s.name]);
  const table = NV.dataTable({
    url: "devices/",
    ordering: "name",
    empty: NV.isTechnician ? "No devices are assigned to you." : "No devices registered yet.",
    filters: [
      { name: "search", type: "search", label: "Search name, reference, IP…" },
      { name: "site", label: "Site", options: sites },
      { name: "category", label: "Category", options: NV.CATEGORIES },
      { name: "status", label: "Status", options: NV.DEVICE_STATUSES },
      { name: "is_active", label: "Lifecycle", options: [["true", "Active"], ["false", "Deactivated"]] },
    ],
    columns: [
      { label: "Device", sort: "name", render: (d) => h("div", {}, link(`/devices/${d.id}/`, d.name),
        h("span", { class: "sub mono" }, d.asset_reference)) },
      { label: "Category", sort: "category", render: (d) => d.category_label },
      { label: "Site", sort: "site__name", render: (d) => link(`/sites/${d.site}/`, d.site_name) },
      { label: "Management IP", render: (d) => h("span", { class: "mono" }, d.management_ip) },
      { label: "Status", sort: "current_status", render: (d) =>
        d.is_active ? status(d.status) : status("inactive", "Deactivated") },
      { label: "Monitoring", render: (d) => (d.monitoring_enabled ? NV.sourceTag(d.provider) : "Off") },
      { label: "Last successful check", sort: "last_success_at", render: (d) => when(d.last_success_at) },
      { label: "Technician", render: (d) => d.assigned_technician_name },
    ],
  });
  NV.setActions(NV.isAdmin && NV.button("Register device",
    () => Forms.device(null, (d) => window.location.assign(`/devices/${d.id}/`)), "btn-primary"));
  NV.render(table.element);
});
