/* Shared helpers. All API data is inserted as text, never as HTML. */
"use strict";

const NV = (() => {
  const body = document.body;
  const me = { role: body.dataset.role, id: Number(body.dataset.userId) };
  const timeZone = body.dataset.timeZone;
  const objectId = body.dataset.objectId;
  const simulation = body.dataset.simulation === "1";
  const isAdmin = me.role === "administrator";
  const isSupervisor = me.role === "supervisor";
  const isTechnician = me.role === "technician";

  /* ---------- DOM ---------- */
  function h(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "class") node.className = value;
      else node.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat()) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child instanceof Node ? child : document.createTextNode(String(child)));
    }
    return node;
  }
  const $ = (selector) => document.querySelector(selector);
  const link = (href, text, cls) => h("a", { href, class: cls }, text);
  const button = (text, onClick, cls = "btn-outline-secondary") =>
    h("button", { type: "button", class: `btn btn-sm ${cls}`, onclick: onClick }, text);

  /* ---------- formatting ---------- */
  const dateTime = new Intl.DateTimeFormat("en-GB", {
    timeZone, day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
  const dateOnly = new Intl.DateTimeFormat("en-GB", {
    timeZone, day: "2-digit", month: "short", year: "numeric",
  });
  const when = (value) => (value ? dateTime.format(new Date(value)) : "—");
  const day = (value) => (value ? dateOnly.format(new Date(value)) : "—");
  const titleCase = (text) =>
    String(text || "").replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
  const orDash = (value) => (value === null || value === undefined || value === "" ? "—" : value);
  const status = (value, label) => h("span", { class: `status s-${value}` }, label || titleCase(value));
  const sourceTag = (source) =>
    source ? h("span", { class: `tag ${source}` }, source === "snmp" ? "SNMP" : "Simulated") : "—";

  /* ---------- API ---------- */
  class ApiError extends Error {
    constructor(statusCode, data) {
      const detail = data && (data.detail || (data.non_field_errors || []).join(" "));
      const fallback = statusCode === 403 ? "You are not allowed to do this."
        : statusCode === 404 ? "This record was not found, or you do not have access to it."
        : statusCode === 400 ? "Please correct the highlighted fields."
        : statusCode === 0 ? "The server could not be reached."
        : "The server could not complete the request.";
      super(Array.isArray(detail) ? detail.join(" ") : detail || fallback);
      this.status = statusCode;
      this.data = data;
    }
  }

  function csrfToken() {
    const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? match[1] : "";
  }

  function query(params) {
    const search = new URLSearchParams();
    for (const [key, value] of Object.entries(params || {})) {
      if (value !== "" && value !== null && value !== undefined) search.set(key, value);
    }
    const text = search.toString();
    return text ? `?${text}` : "";
  }

  async function api(path, { method = "GET", data, params } = {}) {
    const headers = { Accept: "application/json" };
    if (data !== undefined) headers["Content-Type"] = "application/json";
    if (method !== "GET") headers["X-CSRFToken"] = csrfToken();
    let response;
    try {
      response = await fetch(`/api/v1/${path}${query(params)}`, {
        method, headers, credentials: "same-origin",
        body: data === undefined ? undefined : JSON.stringify(data),
      });
    } catch {
      throw new ApiError(0);
    }
    const isJson = (response.headers.get("content-type") || "").includes("json");
    const payload = isJson ? await response.json() : null;
    if (response.status === 403 && payload && /credentials were not provided/i.test(payload.detail)) {
      window.location.assign(`/login/?next=${encodeURIComponent(window.location.pathname)}`);
    }
    if (!response.ok) throw new ApiError(response.status, payload);
    return payload;
  }

  /* Follow pagination, for drop-down lists. */
  async function all(path, params = {}) {
    const results = [];
    for (let page = 1; page <= 20; page += 1) {
      const data = await api(path, { params: { ...params, page, page_size: 100 } });
      results.push(...data.results);
      if (!data.next) break;
    }
    return results;
  }

  const options = {
    technicians: async () =>
      (await api("technicians/")).map((t) => [t.id, t.display_name]),
    sites: async () =>
      (await all("sites/")).filter((s) => s.status === "active").map((s) => [s.id, s.name]),
    devices: async () =>
      (await all("devices/", { is_active: true })).map((d) => [d.id, `${d.name} (${d.asset_reference})`]),
  };

  /* ---------- messages and dialogs ---------- */
  function toast(message, kind = "ok") {
    const node = h("div", { class: `toast-item ${kind}` }, message);
    $("#toasts").append(node);
    setTimeout(() => node.remove(), kind === "error" ? 7000 : 3500);
  }

  function confirmAction(title, text, confirmLabel = "Confirm") {
    return new Promise((resolve) => {
      const dialog = h("dialog", { "aria-label": title });
      const done = (answer) => { dialog.close(); dialog.remove(); resolve(answer); };
      dialog.append(
        h("header", {}, h("h2", {}, title)),
        h("p", { class: "dialog-text" }, text),
        h("footer", {}, button("Cancel", () => done(false)),
          button(confirmLabel, () => done(true), "btn-primary")),
      );
      dialog.addEventListener("cancel", () => done(false));
      body.append(dialog);
      dialog.showModal();
    });
  }

  function control(field, value) {
    const id = `f-${field.name}`;
    if (field.type === "select") {
      const select = h("select", { id, name: field.name, class: "form-select", required: field.required });
      if (!field.required || value === undefined || value === null) {
        select.append(h("option", { value: "" }, field.blank || "—"));
      }
      for (const [key, label] of field.options) {
        select.append(h("option", { value: key, selected: String(key) === String(value) }, label));
      }
      return select;
    }
    if (field.type === "textarea") {
      return h("textarea", { id, name: field.name, class: "form-control", rows: 3, required: field.required },
        value || "");
    }
    if (field.type === "checkbox") {
      return h("input", { id, name: field.name, type: "checkbox", class: "form-check-input", checked: !!value });
    }
    const type = field.type === "datetime" ? "datetime-local" : field.type || "text";
    const shown = field.type === "datetime" && value ? value.slice(0, 16) : value;
    return h("input", {
      id, name: field.name, type, class: "form-control", value: shown ?? "", required: field.required,
      min: field.min, max: field.max, autocomplete: type === "password" ? "new-password" : "off",
    });
  }

  function readValue(field, input) {
    if (field.type === "checkbox") return input.checked;
    const value = field.type === "password" ? input.value : input.value.trim();
    if (value === "" && ["select", "date", "datetime", "number"].includes(field.type)) return null;
    if (field.type === "number") return Number(value);
    return value;
  }

  /* A modal form. `submit` receives the values; server errors appear beside their fields. */
  function formDialog({ title, fields, values = {}, submitLabel = "Save", submit }) {
    const dialog = h("dialog", { "aria-label": title });
    const errorBox = h("div", { class: "alert alert-danger form-error", role: "alert", hidden: true });
    const inputs = new Map();
    const grid = h("div", { class: "fields" });
    for (const field of fields) {
      const input = control(field, values[field.name]);
      const feedback = h("div", { class: "invalid-feedback" });
      inputs.set(field.name, { field, input, feedback });
      grid.append(h("div", { class: field.wide || field.type === "textarea" ? "wide" : "" },
        h("label", { for: input.id }, field.label + (field.required ? " *" : "")),
        input, feedback, field.help ? h("div", { class: "help" }, field.help) : null));
    }
    const save = h("button", { type: "submit", class: "btn btn-sm btn-primary" }, submitLabel);
    const close = () => { dialog.close(); dialog.remove(); };
    const form = h("form", { novalidate: true },
      h("header", {}, h("h2", {}, title)), errorBox, grid,
      h("footer", {}, button("Cancel", close), save));

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      errorBox.hidden = true;
      let valid = true;
      for (const { input, feedback } of inputs.values()) {
        const ok = input.checkValidity();
        input.classList.toggle("is-invalid", !ok);
        feedback.textContent = ok ? "" : input.validationMessage;
        valid = valid && ok;
      }
      if (!valid) return;
      const data = {};
      for (const [name, { field, input }] of inputs) data[name] = readValue(field, input);
      save.disabled = true;
      try {
        await submit(data);
        close();
      } catch (error) {
        const messages = [];
        for (const [name, value] of Object.entries(error.data || {})) {
          const target = inputs.get(name);
          const text = [].concat(value).join(" ");
          if (target) {
            target.input.classList.add("is-invalid");
            target.feedback.textContent = text;
          } else messages.push(text);
        }
        errorBox.textContent = messages.join(" ") || error.message;
        errorBox.hidden = false;
        save.disabled = false;
      }
    });
    dialog.addEventListener("cancel", close);
    dialog.append(form);
    body.append(dialog);
    dialog.showModal();
  }

  /* Run an action, report the outcome, then refresh. */
  async function act(work, message, after) {
    try {
      await work();
      if (message) toast(message);
      if (after) await after();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  /* ---------- layout ---------- */
  const panel = (title, content, extra) =>
    h("section", { class: "panel" },
      title ? h("header", {}, h("h2", {}, title), extra || null) : null, content);
  const facts = (pairs) =>
    h("dl", { class: "facts" }, pairs.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, orDash(v))]));
  const metric = (label, value, { href, tone } = {}) =>
    h(href ? "a" : "div", { class: `metric ${tone || ""}`, href },
      h("b", {}, orDash(value)), h("span", {}, label));
  const state = (message, cls = "") => h("p", { class: `state ${cls}` }, message);

  function simpleTable(headers, rows, emptyMessage = "Nothing to show.") {
    if (!rows.length) return state(emptyMessage);
    return h("div", { class: "table-wrap" }, h("table", { class: "data" },
      h("thead", {}, h("tr", {}, headers.map((x) => h("th", { scope: "col" }, x)))),
      h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell) => h("td", {}, cell ?? "—")))))));
  }

  /* A server-backed table with search, filters, sorting, paging and all three states. */
  function dataTable({ url, columns, filters = [], params = {}, empty = "No records yet.", pageSize = 25, ordering = "" }) {
    const initial = new URLSearchParams(window.location.search);
    const current = { page: 1, ordering };
    const toolbar = h("div", { class: "toolbar" });
    const content = h("div", {});
    const element = h("section", { class: "panel" }, filters.length ? toolbar : null, content);
    let sequence = 0;

    for (const filter of filters) {
      let input;
      const preset = initial.get(filter.name) || "";
      if (filter.type === "search") {
        input = h("input", { type: "search", class: "form-control", placeholder: filter.label,
          "aria-label": filter.label, value: preset });
        let timer;
        input.addEventListener("input", () => {
          clearTimeout(timer);
          timer = setTimeout(() => { current[filter.name] = input.value.trim(); current.page = 1; load(); }, 300);
        });
      } else {
        input = h("select", { class: "form-select", "aria-label": filter.label },
          h("option", { value: "" }, `${filter.label}: all`),
          filter.options.map(([k, label]) => h("option", { value: k, selected: String(k) === preset }, label)));
        input.addEventListener("change", () => { current[filter.name] = input.value; current.page = 1; load(); });
      }
      current[filter.name] = preset;
      toolbar.append(input);
    }

    function header(column) {
      if (!column.sort) return h("th", { scope: "col" }, column.label);
      const ascending = current.ordering === column.sort;
      const descending = current.ordering === `-${column.sort}`;
      return h("th", { scope: "col", "aria-sort": ascending ? "ascending" : descending ? "descending" : "none" },
        h("button", { type: "button", onclick: () => {
          current.ordering = ascending ? `-${column.sort}` : column.sort;
          current.page = 1;
          load();
        } }, `${column.label}${ascending ? " ↑" : descending ? " ↓" : " ↕"}`));
    }

    async function load() {
      const mine = ++sequence;
      if (!content.firstChild) content.append(state("Loading…"));
      try {
        const data = await api(url, { params: { ...params, ...current, page_size: pageSize } });
        if (mine !== sequence) return;
        if (!data.results.length) {
          const filtered = filters.some((f) => current[f.name]);
          content.replaceChildren(state(filtered ? "No records match these filters." : empty));
          return;
        }
        const first = (current.page - 1) * pageSize + 1;
        const previous = button("Previous", () => { current.page -= 1; load(); });
        const next = button("Next", () => { current.page += 1; load(); });
        previous.disabled = !data.previous;
        next.disabled = !data.next;
        content.replaceChildren(
          h("div", { class: "table-wrap" }, h("table", { class: "data" },
            h("thead", {}, h("tr", {}, columns.map(header))),
            h("tbody", {}, data.results.map((row) =>
              h("tr", {}, columns.map((c) => h("td", {}, c.render(row) ?? "—"))))))),
          h("div", { class: "pager" },
            h("span", {}, `${first}–${first + data.results.length - 1} of ${data.count}`),
            h("div", {}, previous, next)));
      } catch (error) {
        if (mine !== sequence) return;
        if (error.status === 404 && current.page > 1) { current.page = 1; load(); return; }
        content.replaceChildren(state(error.message, "error"), h("p", { class: "state" }, button("Try again", load)));
      }
    }
    load();
    return { element, reload: load };
  }

  /* ---------- charts ---------- */
  const COLORS = {
    online: "#1f7a4d", offline: "#b3362a", warning: "#c08416", unknown: "#8a96a3",
    low: "#8a96a3", medium: "#3b76a8", high: "#c08416", critical: "#b3362a",
    open: "#3b76a8", assigned: "#6a5acd", in_progress: "#c08416", resolved: "#1f7a4d", closed: "#8a96a3",
  };
  const SERIES = ["#0f766e", "#3b76a8", "#b8c0c8"];

  function chart(title, data, type, extra = {}) {
    const values = data.datasets.flatMap((d) => d.data);
    const tag = data.note ? h("span", { class: `tag ${data.note.startsWith("Simulated") ? "simulated" : ""}` }, data.note) : null;
    if (!values.some((v) => v !== null && (type === "line" || v > 0))) {
      return panel(title, state("No data recorded for this chart yet."), tag);
    }
    const canvas = h("canvas", { role: "img",
      "aria-label": `${title}: ${data.labels.map((l, i) => `${l} ${data.datasets[0].data[i] ?? "no data"}`).join(", ")}` });
    const element = panel(title, h("div", { class: "body" }, h("div", { class: "chart-box" }, canvas)), tag);
    const datasets = data.datasets.map((set, index) => {
      const colour = data.keys ? data.keys.map((k) => COLORS[k]) : SERIES[index % SERIES.length];
      return { ...set, backgroundColor: colour, borderColor: type === "doughnut" ? "#fff" : colour,
        borderWidth: type === "line" ? 2 : 1, pointRadius: 2, spanGaps: false, tension: 0 };
    });
    new Chart(canvas, {
      type,
      data: { labels: data.labels, datasets },
      options: {
        maintainAspectRatio: false, animation: false,
        plugins: { legend: { display: type === "doughnut" || datasets.length > 1, position: type === "doughnut" ? "right" : "bottom" } },
        scales: type === "doughnut" ? {} : {
          y: { beginAtZero: !extra.min, suggestedMin: extra.min, max: extra.max, stacked: !!extra.stacked, ticks: { precision: extra.precision ?? 0 } },
          x: { stacked: !!extra.stacked, grid: { display: false } },
        },
      },
    });
    return element;
  }

  /* ---------- page ---------- */
  function setTitle(title, subtitle) {
    $("#page-title").textContent = title;
    document.title = `${title} · NETRIVANTA`;
    $("#page-subtitle").replaceChildren(...[].concat(subtitle || []).map((x) =>
      x instanceof Node ? x : document.createTextNode(x)));
  }
  const setActions = (...nodes) => $("#page-actions").replaceChildren(...nodes.filter(Boolean));
  const render = (...nodes) => $("#page-body").replaceChildren(...nodes.filter(Boolean));

  async function page(work) {
    try {
      await work();
    } catch (error) {
      console.error(error);
      render(panel(null, h("div", {}, state(error.message, "error"),
        h("p", { class: "state" }, button("Reload", () => window.location.reload())))));
    }
  }

  async function refreshUnread() {
    try {
      const { unread } = await api("notifications/unread-count/");
      const badge = $("#unread-count");
      badge.textContent = unread > 99 ? "99+" : unread;
      badge.hidden = unread === 0;
    } catch { /* the badge is optional */ }
  }

  $("#menu-toggle").addEventListener("click", (event) => {
    const open = $("#sidebar").classList.toggle("open");
    event.currentTarget.setAttribute("aria-expanded", String(open));
  });
  refreshUnread();
  setInterval(refreshUnread, 60000);

  const LEVELS = [["low", "Low"], ["medium", "Medium"], ["high", "High"], ["critical", "Critical"]];
  const CATEGORIES = [["router", "Router"], ["switch", "Switch"], ["server", "Server"],
    ["access_point", "Access point"], ["firewall", "Firewall"], ["other", "Other equipment"]];
  const DEVICE_STATUSES = [["online", "Online"], ["offline", "Offline"], ["warning", "Warning"], ["unknown", "Unknown"]];
  const INCIDENT_STATUSES = [["open", "Open"], ["assigned", "Assigned"], ["in_progress", "In progress"],
    ["resolved", "Resolved"], ["closed", "Closed"]];
  const MAINTENANCE_STATUSES = [["planned", "Planned"], ["scheduled", "Scheduled"], ["in_progress", "In progress"],
    ["completed", "Completed"], ["cancelled", "Cancelled"]];

  return {
    me, isAdmin, isSupervisor, isTechnician, objectId, simulation,
    h, $, link, button, when, day, titleCase, orDash, status, sourceTag,
    api, all, query, options, toast, confirm: confirmAction, formDialog, act,
    panel, facts, metric, state, simpleTable, dataTable, chart,
    setTitle, setActions, render, page, refreshUnread,
    LEVELS, CATEGORIES, DEVICE_STATUSES, INCIDENT_STATUSES, MAINTENANCE_STATUSES,
  };
})();
