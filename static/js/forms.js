/* Forms used on more than one page. */
"use strict";

const Forms = (() => {
  async function device(existing, done) {
    const [sites, technicians] = await Promise.all([NV.options.sites(), NV.options.technicians()]);
    NV.formDialog({
      title: existing ? `Edit ${existing.name}` : "Register device",
      values: existing || { criticality: "medium" },
      fields: [
        { name: "name", label: "Device name", required: true },
        { name: "asset_reference", label: "Asset reference", required: true },
        { name: "category", label: "Category", type: "select", options: NV.CATEGORIES, required: true },
        { name: "management_ip", label: "Management IP address", required: true },
        { name: "site", label: "Site", type: "select", options: sites, required: true },
        { name: "criticality", label: "Criticality", type: "select", options: NV.LEVELS, required: true,
          help: "Sets the severity of automatic incidents." },
        { name: "manufacturer", label: "Manufacturer" },
        { name: "model", label: "Model" },
        { name: "serial_number", label: "Serial number" },
        { name: "physical_location", label: "Physical location" },
        { name: "installation_date", label: "Installation date", type: "date" },
        { name: "assigned_technician", label: "Assigned technician", type: "select", options: technicians },
        { name: "description", label: "Description", type: "textarea" },
      ],
      submit: async (data) => {
        const saved = await NV.api(existing ? `devices/${existing.id}/` : "devices/",
          { method: existing ? "PATCH" : "POST", data });
        NV.toast(existing ? "Device updated." : "Device registered. Enable monitoring from its page.");
        done(saved);
      },
    });
  }

  async function site(existing, done) {
    const technicians = await NV.options.technicians();
    NV.formDialog({
      title: existing ? `Edit ${existing.name}` : "Add site",
      values: existing || {},
      fields: [
        { name: "name", label: "Site name", required: true },
        { name: "reference", label: "Site reference", required: true },
        { name: "address", label: "Address", wide: true },
        { name: "responsible_technician", label: "Responsible technician", type: "select", options: technicians },
        { name: "description", label: "Description", type: "textarea" },
      ],
      submit: async (data) => {
        const saved = await NV.api(existing ? `sites/${existing.id}/` : "sites/",
          { method: existing ? "PATCH" : "POST", data });
        NV.toast(existing ? "Site updated." : "Site added.");
        done(saved);
      },
    });
  }

  async function incident({ deviceId } = {}, done) {
    const devices = await NV.options.devices();
    NV.formDialog({
      title: "Report an incident",
      values: { device: deviceId, severity: "medium" },
      submitLabel: "Create incident",
      fields: [
        { name: "title", label: "Title", required: true, wide: true },
        { name: "device", label: "Affected device", type: "select", options: devices, required: true },
        { name: "severity", label: "Severity", type: "select", options: NV.LEVELS, required: true },
        { name: "description", label: "Description", type: "textarea", required: true },
      ],
      submit: async (data) => done(await NV.api("incidents/", { method: "POST", data })),
    });
  }

  async function maintenance(existing, { deviceId } = {}, done) {
    const [devices, technicians] = await Promise.all([NV.options.devices(), NV.options.technicians()]);
    const running = existing && existing.status === "in_progress";
    const fields = [
      existing ? null : { name: "device", label: "Device", type: "select", options: devices, required: true },
      running ? null : { name: "maintenance_type", label: "Type", type: "select", required: true,
        options: [["preventive", "Preventive"], ["corrective", "Corrective"]] },
      running ? null : { name: "scheduled_for", label: "Scheduled date and time", type: "datetime" },
      running ? null : { name: "estimated_minutes", label: "Estimated duration (minutes)", type: "number",
        min: 5, max: 10080, required: true },
      running ? null : { name: "assigned_to", label: "Technician", type: "select", options: technicians,
        help: "With a date and a technician the task becomes Scheduled." },
      { name: "description", label: "Description", type: "textarea", required: true },
      { name: "notes", label: "Additional notes", type: "textarea" },
    ].filter(Boolean);
    NV.formDialog({
      title: existing ? `Edit ${existing.reference}` : "Plan maintenance",
      values: existing || { device: deviceId, maintenance_type: "preventive", estimated_minutes: 60 },
      fields,
      submit: async (data) => done(await NV.api(existing ? `maintenance/${existing.id}/` : "maintenance/",
        { method: existing ? "PATCH" : "POST", data })),
    });
  }

  async function intervention(existing, preset, done) {
    const devices = existing || preset.device ? [] : await NV.options.devices();
    const technicians = NV.isAdmin && !existing ? await NV.options.technicians() : [];
    const now = new Intl.DateTimeFormat("sv-SE", {
      timeZone: document.body.dataset.timeZone, dateStyle: "short", timeStyle: "short",
    }).format(new Date()).replace(" ", "T");
    const fields = [
      existing || preset.device ? null
        : { name: "device", label: "Device", type: "select", options: devices, required: true },
      technicians.length
        ? { name: "technician", label: "Technician", type: "select", options: technicians, required: true } : null,
      { name: "performed_at", label: "Date and time", type: "datetime", required: true },
      { name: "outcome", label: "Outcome", type: "select", required: true,
        options: [["resolved", "Problem resolved"], ["partial", "Partially resolved"],
          ["unresolved", "Not resolved"], ["escalated", "Escalated"]] },
      { name: "problem", label: "Problem description", type: "textarea", required: true },
      { name: "diagnostics", label: "Diagnostic information", type: "textarea" },
      { name: "actions_performed", label: "Actions performed", type: "textarea", required: true },
      { name: "notes", label: "Additional notes", type: "textarea" },
    ].filter(Boolean);
    NV.formDialog({
      title: existing ? `Edit ${existing.reference}` : "Record an intervention",
      values: existing || { performed_at: now, ...preset },
      fields,
      submit: async (data) => {
        const payload = existing ? data : { ...preset, ...data };
        const saved = await NV.api(existing ? `interventions/${existing.id}/` : "interventions/",
          { method: existing ? "PATCH" : "POST", data: payload });
        NV.toast(`${saved.reference} saved.`);
        done(saved);
      },
    });
  }

  return { device, site, incident, maintenance, intervention };
})();
