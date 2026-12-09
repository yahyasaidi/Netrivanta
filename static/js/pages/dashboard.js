"use strict";

NV.page(async () => {
  const { h, link, status, when, panel, metric, simpleTable } = NV;
  const data = await NV.api("dashboard/summary/");
  const role = data.role;
  NV.setTitle("Dashboard", data.last_check_at
    ? `Last monitoring check recorded ${when(data.last_check_at)}`
    : "No monitoring checks recorded yet. Start the monitoring worker.");

  const incidentTable = (rows, empty) => simpleTable(["Incident", "Severity", "Status", "Technician"],
    rows.map((i) => [
      h("div", {}, link(`/incidents/${i.id}/`, i.reference), h("span", { class: "sub" }, i.title)),
      status(i.severity), status(i.status, i.status_label), i.assigned_to || "Unassigned",
    ]), empty);
  const taskTable = (rows) => simpleTable(["Task", "Device", "Scheduled", "Status"],
    rows.map((m) => [link(`/maintenance/${m.id}/`, m.reference), m.device, when(m.scheduled_for),
      status(m.status, m.status_label)]), "No upcoming maintenance.");

  const charts = (names) => {
    const holder = h("div", { class: names.length > 2 ? "grid-3" : "grid-2" });
    const config = {
      "device-status": ["Device status", "doughnut"],
      availability: ["Availability, last 14 days (%)", "line", { max: 100, min: 80 }],
      "response-time": ["Average response time, last 14 days (ms)", "line"],
      "incident-severity": ["Unresolved incidents by severity", "bar"],
      "incident-status": ["Incidents by status", "bar"],
      maintenance: ["Maintenance activity by week", "bar", { stacked: true }],
    };
    for (const name of names) {
      const [title, type, extra] = config[name];
      const slot = panel(title, NV.state("Loading…"));
      holder.append(slot);
      NV.api(`dashboard/charts/${name}/`)
        .then((series) => slot.replaceWith(NV.chart(title, series, type, extra)))
        .catch((error) => slot.replaceWith(panel(title, NV.state(error.message, "error"))));
    }
    return holder;
  };

  if (role === "administrator") {
    const d = data.devices;
    NV.render(
      h("div", { class: "metrics" },
        metric("Registered devices", d.total, { href: "/devices/?is_active=true" }),
        metric("Online", d.online, { href: "/devices/?status=online", tone: "ok" }),
        metric("Offline", d.offline, { href: "/devices/?status=offline", tone: d.offline ? "bad" : "" }),
        metric("Warning", d.warning, { href: "/devices/?status=warning", tone: d.warning ? "warn" : "" }),
        metric("Unknown", d.unknown, { href: "/devices/?status=unknown" }),
        metric("Open incidents", data.open_incidents, { href: "/incidents/?active=true" }),
        metric("Critical incidents", data.critical_incidents,
          { href: "/incidents/?severity=critical&active=true", tone: data.critical_incidents ? "bad" : "" }),
        metric("Overdue maintenance", data.overdue_maintenance,
          { href: "/maintenance/?view=overdue", tone: data.overdue_maintenance ? "warn" : "" })),
      charts(["device-status", "availability", "response-time"]),
      h("div", { class: "grid-2" },
        panel("Unresolved incidents", incidentTable(data.active_incident_list, "No unresolved incidents.")),
        panel("Upcoming maintenance", taskTable(data.upcoming_maintenance))),
      charts(["incident-severity", "incident-status", "maintenance"]),
      panel("Recent activity", simpleTable(["When", "Who", "What"],
        data.recent_activity.map((a) => [when(a.at), a.actor, a.description]), "No activity yet.")));
  } else if (role === "technician") {
    NV.render(
      h("div", { class: "metrics" },
        metric("Assigned devices", data.assigned_devices, { href: "/devices/" }),
        metric("Assigned incidents", data.assigned_incidents, { href: `/incidents/?assigned_to=${NV.me.id}&active=true` }),
        metric("Awaiting an intervention record", data.pending_interventions,
          { tone: data.pending_interventions ? "warn" : "" }),
        metric("Overdue maintenance", data.overdue_maintenance, { tone: data.overdue_maintenance ? "bad" : "" })),
      h("div", { class: "grid-2" },
        panel("My incidents", incidentTable(data.active_incident_list, "No incidents are assigned to you.")),
        panel("My upcoming maintenance", taskTable(data.upcoming_maintenance))),
      h("div", { class: "grid-2" },
        panel("Pending interventions", incidentTable(data.pending_intervention_list,
          "Every assigned incident has an intervention record.")),
        panel("Recently updated tasks", simpleTable(["Incident", "Status", "Updated"],
          data.recently_updated.map((i) => [link(`/incidents/${i.id}/`, i.reference),
            status(i.status, i.status_label), when(i.updated_at)]), "Nothing yet."))),
      panel("My devices", simpleTable(["Device", "Site", "Status"],
        data.device_list.map((d) => [link(`/devices/${d.id}/`, d.name), d.site, status(d.status)]),
        "No devices are assigned to you.")));
  } else {
    const completion = data.maintenance_completion;
    NV.render(
      h("div", { class: "metrics" },
        data.availability.map((a) => metric(
          `Availability, ${a.days} days (${a.source === "snmp" ? "SNMP" : "simulated"})`,
          a.availability_pct === null ? "No data" : `${a.availability_pct}%`)),
        metric("Open incidents", data.open_incidents, { href: "/incidents/?active=true" }),
        metric("Critical", data.critical_incidents, { tone: data.critical_incidents ? "bad" : "" }),
        metric("Unassigned", data.unassigned_incidents,
          { href: "/incidents/?status=open", tone: data.unassigned_incidents ? "warn" : "" }),
        metric(`Maintenance completed, 30 days (${completion.completed} of ${completion.due})`,
          completion.pct === null ? "None due" : `${completion.pct}%`)),
      charts(["incident-severity", "incident-status", "maintenance"]),
      h("div", { class: "grid-2" },
        panel("Critical incidents", incidentTable(data.critical_incident_list, "No critical incidents.")),
        panel("Technician workload", simpleTable(["Technician", "Active incidents", "Open maintenance"],
          data.technician_workload.map((t) => [t.name, t.active_incidents, t.open_maintenance]),
          "No technicians."))),
      charts(["availability", "device-status"]),
      panel("Site performance, last 30 days", simpleTable(
        ["Site", "Devices", "Availability", "Incidents opened", "Unresolved", "Maintenance completed"],
        data.site_performance.map((s) => [link(`/sites/${s.id}/`, s.name), s.devices,
          s.availability_pct === null ? "No data" : `${s.availability_pct}%`,
          s.incidents_opened, s.incidents_active, s.maintenance_completed]), "No sites."),
        NV.sourceTag(data.site_performance_source)));
  }
});
