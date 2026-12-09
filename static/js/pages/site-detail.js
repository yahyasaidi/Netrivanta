"use strict";

NV.page(async () => {
  const { h, link, status, when, panel } = NV;
  const id = NV.objectId;

  async function transfer(site) {
    const targets = (await NV.options.sites()).filter(([key]) => key !== site.id);
    NV.formDialog({
      title: `Move all equipment from ${site.name}`,
      submitLabel: "Move devices",
      fields: [{ name: "target_site", label: "Destination site", type: "select", options: targets, required: true, wide: true }],
      submit: async (data) => {
        const result = await NV.api(`sites/${id}/transfer-devices/`, { method: "POST", data });
        NV.toast(`${result.moved} device(s) moved.`);
        await load();
      },
    });
  }

  async function load() {
    const [site, devices, incidents, tasks] = await Promise.all([
      NV.api(`sites/${id}/`),
      NV.all("devices/", { site: id }),
      NV.api("incidents/", { params: { site: id, page_size: 10 } }),
      NV.api("maintenance/", { params: { site: id, page_size: 10 } }),
    ]);
    NV.setTitle(site.name, [`${site.reference} · `, status(site.status)]);
    const active = site.status === "active";
    NV.setActions(
      NV.isAdmin && NV.button("Edit", () => Forms.site(site, load)),
      NV.isAdmin && site.device_count > 0 && NV.button("Transfer devices", () => transfer(site)),
      NV.isAdmin && active && NV.button("Archive site", async () => {
        if (await NV.confirm("Archive site", "The site and its history are kept, but no equipment can be added.", "Archive")) {
          NV.act(() => NV.api(`sites/${id}/archive/`, { method: "POST" }), "Site archived.", load);
        }
      }, "btn-outline-danger"));

    NV.render(
      panel("Site details", h("div", { class: "body" }, NV.facts([
        ["Address", site.address], ["Responsible technician", site.responsible_technician_name],
        ["Active equipment", site.device_count], ["Description", site.description],
      ]))),
      panel("Equipment", NV.simpleTable(["Device", "Category", "Management IP", "Status"],
        devices.map((d) => [link(`/devices/${d.id}/`, d.name), d.category_label,
          h("span", { class: "mono" }, d.management_ip),
          d.is_active ? status(d.status) : status("inactive", "Deactivated")]), "No equipment at this site.")),
      h("div", { class: "grid-2" },
        panel("Incidents at this site", NV.simpleTable(["Incident", "Severity", "Status"],
          incidents.results.map((i) => [h("div", {}, link(`/incidents/${i.id}/`, i.reference),
            h("span", { class: "sub" }, i.title)), status(i.severity), status(i.status, i.status_label)]),
          "No incidents."), link(`/incidents/?site=${id}`, "All")),
        panel("Maintenance history", NV.simpleTable(["Task", "Device", "Scheduled", "Status"],
          tasks.results.map((m) => [link(`/maintenance/${m.id}/`, m.reference), m.device_name,
            when(m.scheduled_for), status(m.status, m.status_label)]), "No maintenance."),
          link(`/maintenance/?site=${id}`, "All"))));
  }
  await load();
});
