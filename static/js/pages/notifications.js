"use strict";

NV.page(async () => {
  const { h, link, when } = NV;
  const refresh = async () => { await table.reload(); NV.refreshUnread(); };
  const markRead = (n) => NV.api(`notifications/${n.id}/read/`, { method: "POST" });
  const table = NV.dataTable({
    url: "notifications/",
    ordering: "-created_at",
    empty: "You have no notifications.",
    filters: [{ name: "unread", label: "Read state", options: [["true", "Unread"], ["false", "Read"]] }],
    columns: [
      { label: "Notification", render: (n) => {
        const title = n.link ? link(n.link, n.title) : h("span", {}, n.title);
        if (!n.read_at && n.link) {
          title.addEventListener("click", async (event) => {
            event.preventDefault();
            try { await markRead(n); } finally { window.location.assign(n.link); }
          });
        }
        return h("div", {}, n.read_at ? title : h("strong", {}, title), h("span", { class: "sub" }, n.kind_label));
      } },
      { label: "Received", sort: "created_at", render: (n) => when(n.created_at) },
      { label: "State", render: (n) => (n.read_at ? "Read" : "Unread") },
      { label: "", render: (n) => (n.read_at ? "" : NV.button("Mark read", () => NV.act(() => markRead(n), null, refresh))) },
    ],
  });
  NV.setActions(NV.button("Mark all read", () => NV.act(
    () => NV.api("notifications/read-all/", { method: "POST" }), "All notifications marked read.", refresh)));
  NV.render(table.element);
});
