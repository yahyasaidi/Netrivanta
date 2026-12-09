"use strict";

NV.page(async () => {
  const { h, link, status, when, day, panel } = NV;
  const id = NV.objectId;

  async function load() {
    const [device, history, incidents, tasks, interventions] = await Promise.all([
      NV.api(`devices/${id}/`),
      NV.api(`devices/${id}/history/`),
      NV.api("incidents/", { params: { device: id, page_size: 10 } }),
      NV.api("maintenance/", { params: { device: id, page_size: 10 } }),
      NV.api("interventions/", { params: { device: id, page_size: 10 } }),
    ]);
    NV.setTitle(device.name, [`${device.category_label} · ${device.asset_reference} · `,
      device.is_active ? status(device.status) : status("inactive", "Deactivated")]);

    const reload = () => load();
    NV.setActions(
      link(`/devices/${id}/monitoring/`, "Monitoring", "btn btn-sm btn-primary"),
      device.is_active && !NV.isSupervisor && NV.button("Report incident",
        () => Forms.incident({ deviceId: device.id }, (i) => window.location.assign(`/incidents/${i.id}/`))),
      device.is_active && !NV.isSupervisor && NV.button("Record intervention",
        () => Forms.intervention(null, { device: device.id }, reload)),
      NV.isAdmin && device.is_active && NV.button("Plan maintenance",
        () => Forms.maintenance(null, { deviceId: device.id }, (m) => window.location.assign(`/maintenance/${m.id}/`))),
      NV.isAdmin && NV.button("Edit", () => Forms.device(device, reload)),
      NV.isAdmin && (device.is_active
        ? NV.button("Deactivate", async () => {
          if (await NV.confirm("Deactivate device",
            "Monitoring stops and pending maintenance is cancelled. All history is kept.", "Deactivate")) {
            NV.act(() => NV.api(`devices/${id}/deactivate/`, { method: "POST" }), "Device deactivated.", load);
          }
        }, "btn-outline-danger")
        : NV.button("Reactivate", () => NV.act(
          () => NV.api(`devices/${id}/reactivate/`, { method: "POST" }), "Device reactivated.", load))));

    NV.render(
      h("div", { class: "grid-2" },
        panel("Equipment", h("div", { class: "body" }, NV.facts([
          ["Manufacturer", device.manufacturer], ["Model", device.model],
          ["Serial number", device.serial_number], ["Management IP", device.management_ip],
          ["Installed", device.installation_date ? day(device.installation_date) : null],
          ["Criticality", NV.titleCase(device.criticality)], ["Description", device.description],
        ]))),
        panel("Location and operation", h("div", { class: "body" }, NV.facts([
          ["Site", link(`/sites/${device.site}/`, device.site_name)],
          ["Physical location", device.physical_location],
          ["Assigned technician", device.assigned_technician_name],
          ["Monitoring", device.monitoring_enabled ? NV.sourceTag(device.provider) : "Disabled"],
          ["Last successful check", when(device.last_success_at)],
          ["Registered", when(device.created_at)], ["Last modified", when(device.updated_at)],
        ])))),
      h("div", { class: "grid-2" },
        panel("Incidents", NV.simpleTable(["Incident", "Severity", "Status"],
          incidents.results.map((i) => [h("div", {}, link(`/incidents/${i.id}/`, i.reference),
            h("span", { class: "sub" }, i.title)), status(i.severity), status(i.status, i.status_label)]),
          "No incidents for this device.")),
        panel("Maintenance", NV.simpleTable(["Task", "Type", "Scheduled", "Status"],
          tasks.results.map((m) => [link(`/maintenance/${m.id}/`, m.reference), m.type_label,
            when(m.scheduled_for), status(m.status, m.status_label)]), "No maintenance recorded."))),
      panel("Interventions", NV.simpleTable(["Reference", "Date", "Technician", "Actions performed", "Outcome"],
        interventions.results.map((i) => [i.reference, when(i.performed_at), i.technician_name,
          i.actions_performed, i.outcome_label]), "No interventions recorded."),
        link(`/interventions/?device=${id}`, "All interventions")),
      panel("Device history", NV.simpleTable(["When", "Type", "Event", "Detail"],
        history.map((e) => [when(e.at), NV.titleCase(e.type), link(e.link, e.title), e.detail]),
        "Nothing has happened to this device yet.")));
  }
  await load();
});
