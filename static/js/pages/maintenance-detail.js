"use strict";

NV.page(async () => {
  const { h, link, status, when, panel } = NV;
  const id = NV.objectId;
  const transition = (data) => NV.api(`maintenance/${id}/transition/`, { method: "POST", data });

  function complete() {
    NV.formDialog({
      title: "Complete maintenance",
      submitLabel: "Mark completed",
      fields: [{ name: "work_performed", label: "Work performed", type: "textarea", required: true }],
      submit: async (data) => {
        await transition({ action: "complete", ...data });
        NV.toast("Maintenance completed.");
        await load();
      },
    });
  }

  async function load() {
    const task = await NV.api(`maintenance/${id}/`);
    const interventions = await NV.api("interventions/", { params: { maintenance: id, page_size: 50 } });
    const can = new Set(task.allowed_actions);
    NV.setTitle(`${task.reference}: ${task.type_label.toLowerCase()} maintenance`,
      [status(task.status, task.status_label), task.is_overdue ? " · " : "",
        task.is_overdue ? status("overdue", "Overdue") : ""]);
    NV.setActions(
      can.has("start") && NV.button("Start work",
        () => NV.act(() => transition({ action: "start" }), "Work started.", load), "btn-primary"),
      can.has("complete") && NV.button("Complete", complete, "btn-primary"),
      !NV.isSupervisor && ["in_progress", "completed"].includes(task.status) && NV.button("Record intervention",
        () => Forms.intervention(null, { device: task.device, maintenance: task.id, problem: task.description }, load)),
      can.has("edit") && NV.button("Edit", () => Forms.maintenance(task, {}, async () => {
        NV.toast("Maintenance updated.");
        await load();
      })),
      can.has("cancel") && NV.button("Cancel task", async () => {
        if (await NV.confirm("Cancel maintenance", "A cancelled task cannot be restarted.", "Cancel task")) {
          NV.act(() => transition({ action: "cancel" }), "Maintenance cancelled.", load);
        }
      }, "btn-outline-danger"));

    NV.render(
      h("div", { class: "grid-2" },
        panel("Schedule", h("div", { class: "body" }, NV.facts([
          ["Device", link(`/devices/${task.device}/`, task.device_name)],
          ["Site", link(`/sites/${task.site}/`, task.site_name)],
          ["Scheduled", when(task.scheduled_for)],
          ["Estimated duration", `${task.estimated_minutes} minutes`],
          ["Technician", task.assigned_to_name || "Unassigned"],
          ["Started", when(task.started_at)], ["Completed", when(task.completed_at)],
        ]))),
        panel("Work", h("div", { class: "body" }, NV.facts([
          ["Description", task.description], ["Work performed", task.work_performed], ["Notes", task.notes],
        ])))),
      panel("Interventions", NV.simpleTable(["Reference", "Date", "Technician", "Actions performed", "Outcome"],
        interventions.results.map((i) => [i.reference, when(i.performed_at), i.technician_name,
          i.actions_performed, i.outcome_label]), "No interventions recorded.")));
  }
  await load();
});
