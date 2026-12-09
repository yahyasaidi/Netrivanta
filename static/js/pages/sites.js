"use strict";

NV.page(async () => {
  const { h, link, status } = NV;
  const table = NV.dataTable({
    url: "sites/",
    ordering: "name",
    empty: "No sites yet.",
    filters: [
      { name: "search", type: "search", label: "Search name, reference, address…" },
      { name: "status", label: "Status", options: [["active", "Active"], ["archived", "Archived"]] },
    ],
    columns: [
      { label: "Site", sort: "name", render: (s) => h("div", {}, link(`/sites/${s.id}/`, s.name),
        h("span", { class: "sub mono" }, s.reference)) },
      { label: "Address", render: (s) => s.address || "—" },
      { label: "Responsible technician", render: (s) => s.responsible_technician_name },
      { label: "Active equipment", sort: "device_count", render: (s) => s.device_count },
      { label: "Status", sort: "status", render: (s) => status(s.status) },
    ],
  });
  NV.setActions(NV.isAdmin && NV.button("Add site",
    () => Forms.site(null, (s) => window.location.assign(`/sites/${s.id}/`)), "btn-primary"));
  NV.render(table.element);
});
