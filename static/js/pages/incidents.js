"use strict";

NV.page(async () => {
  const { h, link, status, when } = NV;
  const sites = (await NV.all("sites/")).map((s) => [s.id, s.name]);
  const technicians = NV.isTechnician ? [[NV.me.id, "Assigned to me"]] : await NV.options.technicians();
  const table = NV.dataTable({
    url: "incidents/",
    ordering: "-created_at",
    empty: "No incidents recorded.",
    filters: [
      { name: "search", type: "search", label: "Search reference, title, device…" },
      { name: "active", label: "State", options: [["true", "Unresolved"], ["false", "Resolved or closed"]] },
      { name: "status", label: "Status", options: NV.INCIDENT_STATUSES },
      { name: "severity", label: "Severity", options: NV.LEVELS },
      { name: "site", label: "Site", options: sites },
      { name: "assigned_to", label: "Technician", options: technicians },
    ],
    columns: [
      { label: "Incident", sort: "reference", render: (i) => h("div", {},
        link(`/incidents/${i.id}/`, i.reference), h("span", { class: "sub" }, i.title)) },
      { label: "Device", render: (i) => h("div", {}, link(`/devices/${i.device}/`, i.device_name),
        h("span", { class: "sub" }, i.site_name)) },
      { label: "Severity", sort: "severity", render: (i) => status(i.severity) },
      { label: "Status", sort: "status", render: (i) => status(i.status, i.status_label) },
      { label: "Origin", render: (i) => (i.source === "automatic" ? "Monitoring" : i.reported_by_name) },
      { label: "Technician", render: (i) => i.assigned_to_name || "Unassigned" },
      { label: "Created", sort: "created_at", render: (i) => when(i.created_at) },
    ],
  });
  NV.setActions(!NV.isSupervisor && NV.button("Report incident",
    () => Forms.incident({}, (i) => window.location.assign(`/incidents/${i.id}/`)), "btn-primary"));
  NV.render(table.element);
});
