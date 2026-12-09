"use strict";

NV.page(async () => {
  const { h, link, when } = NV;
  const devices = (await NV.all("devices/")).map((d) => [d.id, d.name]);
  const table = NV.dataTable({
    url: "interventions/",
    ordering: "-performed_at",
    empty: "No interventions recorded.",
    filters: [
      { name: "search", type: "search", label: "Search reference, problem, action…" },
      { name: "device", label: "Device", options: devices },
      { name: "outcome", label: "Outcome", options: [["resolved", "Problem resolved"], ["partial", "Partially resolved"],
        ["unresolved", "Not resolved"], ["escalated", "Escalated"]] },
    ],
    columns: [
      { label: "Reference", sort: "reference", render: (i) => h("div", {}, i.reference,
        h("span", { class: "sub" }, when(i.performed_at))) },
      { label: "Technician", render: (i) => i.technician_name },
      { label: "Device", render: (i) => link(`/devices/${i.device}/`, i.device_name) },
      { label: "Related", render: (i) => h("div", {},
        i.incident ? link(`/incidents/${i.incident}/`, i.incident_reference) : null,
        i.maintenance ? link(`/maintenance/${i.maintenance}/`, i.maintenance_reference) : null,
        !i.incident && !i.maintenance ? "—" : null) },
      { label: "Problem and actions", render: (i) => h("div", {}, i.problem,
        h("span", { class: "sub" }, `Actions: ${i.actions_performed}`),
        i.diagnostics ? h("span", { class: "sub" }, `Diagnostics: ${i.diagnostics}`) : null,
        i.notes ? h("span", { class: "sub" }, `Notes: ${i.notes}`) : null) },
      { label: "Outcome", render: (i) => i.outcome_label },
      { label: "", render: (i) => (NV.isAdmin || (NV.isTechnician && i.technician === NV.me.id)
        ? NV.button("Edit", () => Forms.intervention(i, {}, () => table.reload())) : "") },
    ],
  });
  NV.setActions(!NV.isSupervisor && NV.button("Record intervention",
    () => Forms.intervention(null, {}, () => table.reload()), "btn-primary"));
  NV.render(table.element);
});
