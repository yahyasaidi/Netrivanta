"use strict";

NV.page(async () => {
  const { panel, h } = NV;

  async function load() {
    const me = await NV.api("me/");
    const edit = NV.button("Edit profile", () => NV.formDialog({
      title: "Edit profile",
      values: me,
      fields: [
        { name: "first_name", label: "First name" }, { name: "last_name", label: "Last name" },
        { name: "email", label: "Email", type: "email" }, { name: "phone", label: "Phone" },
      ],
      submit: async (data) => {
        await NV.api("me/", { method: "PATCH", data });
        NV.toast("Profile saved.");
        await load();
      },
    }));
    const password = NV.button("Change password", () => NV.formDialog({
      title: "Change password",
      submitLabel: "Change password",
      fields: [
        { name: "current_password", label: "Current password", type: "password", required: true, wide: true },
        { name: "new_password", label: "New password", type: "password", required: true, wide: true,
          help: "At least 10 characters, not a common password." },
      ],
      submit: async (data) => {
        await NV.api("me/password/", { method: "POST", data });
        NV.toast("Password changed.");
      },
    }));
    NV.setActions(edit, password);
    NV.render(panel("Account", h("div", { class: "body" }, NV.facts([
      ["Username", me.username], ["Name", me.display_name], ["Email", me.email], ["Phone", me.phone],
      ["Role", NV.titleCase(me.role)], ["Time zone", document.body.dataset.timeZone],
    ]))));
  }
  await load();
});
