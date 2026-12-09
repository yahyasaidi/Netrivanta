"use strict";

NV.page(async () => {
  const table = NV.dataTable({
    url: "activity/",
    ordering: "-created_at",
    pageSize: 50,
    filters: [{ name: "search", type: "search", label: "Search description, action, user…" }],
    columns: [
      { label: "When", sort: "created_at", render: (a) => NV.when(a.created_at) },
      { label: "Who", render: (a) => a.actor_name },
      { label: "Action", render: (a) => NV.h("span", { class: "mono" }, a.action) },
      { label: "Description", render: (a) => a.description },
    ],
  });
  NV.render(table.element);
});
