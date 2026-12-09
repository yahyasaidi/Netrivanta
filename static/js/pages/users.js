"use strict";

NV.page(async () => {
  const { h, status, when } = NV;
  const ROLES = [["administrator", "Administrator"], ["supervisor", "Supervisor"], ["technician", "Network technician"]];

  function form(user) {
    NV.formDialog({
      title: user ? `Edit ${user.username}` : "Create account",
      values: user ? { ...user, password: "" } : { role: "technician" },
      fields: [
        { name: "username", label: "Username", required: true },
        { name: "role", label: "Role", type: "select", options: ROLES, required: true },
        { name: "first_name", label: "First name" },
        { name: "last_name", label: "Last name" },
        { name: "email", label: "Email", type: "email", help: "Needed for password reset." },
        { name: "phone", label: "Phone" },
        { name: "password", label: user ? "New password (optional)" : "Initial password", type: "password",
          required: !user, wide: true, help: "At least 10 characters, not a common password." },
      ],
      submit: async (data) => {
        if (!data.password) delete data.password;
        await NV.api(user ? `users/${user.id}/` : "users/", { method: user ? "PATCH" : "POST", data });
        NV.toast(user ? "Account updated." : "Account created.");
        await table.reload();
      },
    });
  }

  async function toggle(user) {
    const action = user.is_active ? "deactivate" : "activate";
    if (user.is_active && !(await NV.confirm("Deactivate account",
      `${user.username} will be signed out and their open work returned to the queue.`, "Deactivate"))) return;
    NV.act(() => NV.api(`users/${user.id}/${action}/`, { method: "POST" }), `Account ${action}d.`, table.reload);
  }

  const table = NV.dataTable({
    url: "users/",
    ordering: "username",
    filters: [
      { name: "search", type: "search", label: "Search name or email…" },
      { name: "role", label: "Role", options: ROLES },
      { name: "is_active", label: "State", options: [["true", "Active"], ["false", "Inactive"]] },
    ],
    columns: [
      { label: "User", sort: "username", render: (u) => h("div", {}, u.display_name,
        h("span", { class: "sub mono" }, u.username)) },
      { label: "Role", sort: "role", render: (u) => ROLES.find(([k]) => k === u.role)[1] },
      { label: "Email", render: (u) => u.email || "—" },
      { label: "Last sign-in", sort: "last_login", render: (u) => when(u.last_login) },
      { label: "State", render: (u) => status(u.is_active ? "active" : "inactive") },
      { label: "", render: (u) => h("div", { class: "d-flex gap-1" },
        NV.button("Edit", () => form(u)),
        u.id === NV.me.id ? null : NV.button(u.is_active ? "Deactivate" : "Activate", () => toggle(u))) },
    ],
  });
  NV.setActions(NV.button("Create account", () => form(null), "btn-primary"));
  NV.render(table.element);
});
