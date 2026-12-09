"use strict";

NV.page(async () => {
  const { h, link, status, when, panel } = NV;
  const id = NV.objectId;
  const post = (path, data) => NV.api(`incidents/${id}/${path}/`, { method: "POST", data });

  async function assign(incident) {
    const technicians = await NV.options.technicians();
    NV.formDialog({
      title: "Assign technician",
      values: { technician: incident.assigned_to },
      fields: [{ name: "technician", label: "Technician", type: "select", options: technicians, wide: true,
        blank: "Unassigned", required: incident.status !== "assigned" }],
      submit: async (data) => { await post("assign", data); NV.toast("Assignment saved."); await load(); },
    });
  }

  function resolve() {
    NV.formDialog({
      title: "Resolve incident",
      submitLabel: "Mark resolved",
      fields: [{ name: "resolution", label: "How was it resolved?", type: "textarea", required: true }],
      submit: async (data) => {
        await post("transition", { action: "resolve", ...data });
        NV.toast("Incident resolved.");
        await load();
      },
    });
  }

  function edit(incident) {
    NV.formDialog({
      title: `Edit ${incident.reference}`,
      values: incident,
      fields: [
        { name: "title", label: "Title", required: true, wide: true },
        { name: "severity", label: "Severity", type: "select", options: NV.LEVELS, required: true },
        { name: "priority", label: "Priority", type: "select", required: true,
          options: [["low", "Low"], ["medium", "Medium"], ["high", "High"], ["urgent", "Urgent"]] },
        { name: "description", label: "Description", type: "textarea", required: true },
      ],
      submit: async (data) => {
        await NV.api(`incidents/${id}/`, { method: "PATCH", data });
        NV.toast("Incident updated.");
        await load();
      },
    });
  }

  function noteForm() {
    const input = h("textarea", { class: "form-control mb-2", rows: 3, required: true,
      "aria-label": "Investigation note", placeholder: "What did you check or find?" });
    const form = h("form", { class: "body" }, input,
      h("button", { type: "submit", class: "btn btn-sm btn-primary" }, "Add note"));
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!input.value.trim()) { NV.toast("Write the note first.", "error"); return; }
      NV.act(() => post("notes", { body: input.value.trim() }), "Note added.", load);
    });
    return form;
  }

  async function load() {
    const incident = await NV.api(`incidents/${id}/`);
    const interventions = await NV.api("interventions/", { params: { incident: id, page_size: 50 } });
    const can = new Set(incident.allowed_actions);
    NV.setTitle(`${incident.reference}: ${incident.title}`,
      [status(incident.status, incident.status_label), " · ", status(incident.severity)]);

    const simple = (action, label, message, cls) => can.has(action) && NV.button(label,
      () => NV.act(() => post("transition", { action }), message, load), cls);
    NV.setActions(
      simple("start", "Start work", "Work started.", "btn-primary"),
      can.has("resolve") && NV.button("Resolve", resolve, "btn-primary"),
      simple("close", "Close incident", "Incident closed.", "btn-primary"),
      simple("reopen", "Reopen", "Incident reopened."),
      can.has("assign") && NV.button(incident.assigned_to ? "Reassign" : "Assign", () => assign(incident)),
      !NV.isSupervisor && NV.button("Record intervention", () => Forms.intervention(null,
        { device: incident.device, incident: incident.id, problem: incident.title }, load)),
      can.has("edit") && NV.button("Edit", () => edit(incident)));

    NV.render(
      h("div", { class: "grid-2" },
        panel("Details", h("div", { class: "body" }, NV.facts([
          ["Device", link(`/devices/${incident.device}/`, incident.device_name)],
          ["Site", link(`/sites/${incident.site}/`, incident.site_name)],
          ["Priority", NV.titleCase(incident.priority)],
          ["Reported by", incident.reported_by_name],
          ["Assigned technician", incident.assigned_to_name || "Unassigned"],
          ["Created", when(incident.created_at)], ["Last update", when(incident.updated_at)],
          ["Resolved", when(incident.resolved_at)], ["Closed", when(incident.closed_at)],
        ]))),
        panel("Description and resolution", h("div", { class: "body" }, NV.facts([
          ["Description", incident.description], ["Resolution", incident.resolution],
        ])))),
      panel("Investigation notes and history", h("div", {},
        h("ul", { class: "plain timeline" }, incident.notes.map((n) =>
          h("li", { class: n.kind },
            h("strong", {}, n.author_name), h("span", { class: "sub" }, when(n.created_at)),
            h("p", {}, n.body)))),
        can.has("note") ? noteForm() : null)),
      panel("Interventions for this incident", NV.simpleTable(
        ["Reference", "Date", "Technician", "Diagnostics", "Actions performed", "Outcome"],
        interventions.results.map((i) => [i.reference, when(i.performed_at), i.technician_name,
          i.diagnostics || "—", i.actions_performed, i.outcome_label]), "No interventions recorded yet.")));
  }
  await load();
});
