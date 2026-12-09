"use strict";

NV.page(async () => {
  const { h, link, status, when } = NV;
  const sites = (await NV.all("sites/")).map((s) => [s.id, s.name]);
  const table = NV.dataTable({
    url: "maintenance/",
    ordering: "-scheduled_for",
    empty: "No maintenance planned yet.",
    filters: [
      { name: "search", type: "search", label: "Search reference, device…" },
      { name: "view", label: "View", options: [["upcoming", "Upcoming"], ["overdue", "Overdue"], ["completed", "Completed"]] },
      { name: "status", label: "Status", options: NV.MAINTENANCE_STATUSES },
      { name: "maintenance_type", label: "Type", options: [["preventive", "Preventive"], ["corrective", "Corrective"]] },
      { name: "site", label: "Site", options: sites },
    ],
    columns: [
      { label: "Task", sort: "reference", render: (m) => h("div", {}, link(`/maintenance/${m.id}/`, m.reference),
        h("span", { class: "sub" }, m.description)) },
      { label: "Device", render: (m) => h("div", {}, link(`/devices/${m.device}/`, m.device_name),
        h("span", { class: "sub" }, m.site_name)) },
      { label: "Type", render: (m) => m.type_label },
      { label: "Scheduled", sort: "scheduled_for", render: (m) => when(m.scheduled_for) },
      { label: "Technician", render: (m) => m.assigned_to_name || "Unassigned" },
      { label: "Status", sort: "status", render: (m) => h("div", {}, status(m.status, m.status_label),
        m.is_overdue ? h("span", { class: "sub" }, status("overdue", "Overdue")) : null) },
    ],
  });
  NV.setActions(NV.isAdmin && NV.button("Plan maintenance",
    () => Forms.maintenance(null, {}, (m) => window.location.assign(`/maintenance/${m.id}/`)), "btn-primary"));
  NV.render(table.element);
});
