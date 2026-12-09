"use strict";

NV.page(async () => {
  const { h, link, status, when, panel, metric } = NV;
  const id = NV.objectId;
  let days = 7;

  function configure(config) {
    NV.formDialog({
      title: "Monitoring settings",
      values: config,
      fields: [
        { name: "enabled", label: "Monitoring enabled", type: "checkbox" },
        { name: "auto_incident", label: "Raise incidents automatically", type: "checkbox" },
        { name: "provider", label: "Provider", type: "select", required: true,
          options: [["simulated", "Simulated"], ["snmp", "SNMP (authorised equipment only)"]] },
        { name: "snmp_credential", label: "SNMP credential name",
          help: "Name of a credential defined in the server environment, never the secret itself." },
        { name: "interval_seconds", label: "Check interval (seconds)", type: "number", min: 30, max: 86400, required: true },
        { name: "failure_threshold", label: "Failures before offline", type: "number", min: 1, max: 20, required: true },
        { name: "recovery_threshold", label: "Successes before recovered", type: "number", min: 1, max: 20, required: true },
        { name: "latency_warning_ms", label: "Slow response warning (ms)", type: "number", min: 1, required: true },
        { name: "loss_warning_pct", label: "Packet loss warning (%)", type: "number", min: 0, max: 100, required: true },
      ],
      submit: async (data) => {
        await NV.api(`devices/${id}/monitoring/config/`, { method: "PATCH", data });
        NV.toast("Monitoring settings saved.");
        await load();
      },
    });
  }

  function simulationPanel(config) {
    if (!NV.isAdmin || !NV.simulation || config.provider !== "simulated") return null;
    const select = h("select", { class: "form-select", "aria-label": "Scenario" },
      [["stable", "Stable"], ["down", "Down"], ["recovering", "Recovering"], ["slow", "Slow response"],
        ["intermittent", "Intermittent"]].map(([k, label]) =>
        h("option", { value: k, selected: k === config.scenario }, label)));
    const apply = (checks) => NV.act(async () => {
      const result = await NV.api(`devices/${id}/simulate/`,
        { method: "POST", data: { scenario: select.value, run_checks: checks } });
      NV.toast(checks ? `Ran ${checks} check(s). Status: ${result.status}.` : "Scenario saved.");
    }, null, async () => { await load(); NV.refreshUnread(); });
    return panel("Simulation controls (development only)",
      h("div", { class: "toolbar" }, select,
        NV.button("Apply scenario", () => apply(0)),
        NV.button("Apply and run 1 check", () => apply(1)),
        NV.button("Apply and run 3 checks", () => apply(3), "btn-primary")),
      NV.sourceTag("simulated"));
  }

  async function load() {
    const [device, config, availability, records, events] = await Promise.all([
      NV.api(`devices/${id}/`),
      NV.api(`devices/${id}/monitoring/config/`),
      NV.api(`devices/${id}/monitoring/availability/`, { params: { days } }),
      NV.api(`devices/${id}/monitoring/records/`, { params: { page_size: 100 } }),
      NV.api(`devices/${id}/monitoring/events/`, { params: { page_size: 15 } }),
    ]);
    NV.setTitle(`${device.name}: monitoring`, [status(device.status), " · ",
      config.enabled ? NV.sourceTag(config.provider) : "Monitoring disabled",
      ` · last check ${when(config.last_check_at)}`]);

    const period = h("select", { class: "form-select form-select-sm w-auto", "aria-label": "Comparison period",
      onchange: (event) => { days = Number(event.target.value); load(); } },
      [[1, "Today"], [7, "7 days"], [30, "30 days"], [90, "90 days"]].map(([v, label]) =>
        h("option", { value: v, selected: v === days }, label)));
    NV.setActions(period,
      link(`/devices/${id}/`, "Device details", "btn btn-sm btn-outline-secondary"),
      NV.button("Refresh", load),
      NV.isAdmin && NV.button("Configure", () => configure(config), "btn-primary"));

    const show = (value, unit) => (value === null ? "No data" : `${value}${unit}`);
    const now = availability.current;
    const before = availability.previous;
    const recent = [...records.results].reverse().filter((r) => r.source === availability.source);
    const timeLabel = new Intl.DateTimeFormat("en-GB", {
      timeZone: document.body.dataset.timeZone, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
    const note = availability.source === "snmp" ? "SNMP measurements" : "Simulated measurements";
    const lossMeasured = availability.source === "simulated";

    NV.render(
      config.last_error ? h("div", { class: "alert alert-warning" }, `Last check error: ${config.last_error}`) : null,
      availability.recurring_problem ? h("div", { class: "alert alert-warning" },
        `Recurring problem: ${availability.outages_last_30_days} outages in the last 30 days.`) : null,
      h("div", { class: "metrics" },
        metric(availability.source === "snmp" ? "SNMP reachability" : "Availability", show(now.availability_pct, "%")),
        metric("Average response (latency)", show(now.average_response_ms, " ms")),
        metric("Failed checks", now.failed, { tone: now.failed ? "bad" : "" }),
        metric("Monitoring coverage", show(now.coverage_pct, "%")),
        metric("Outages, 30 days", availability.outages_last_30_days)),
      simulationPanel(config),
      h("div", { class: "grid-2" },
        NV.chart("Response time, latest checks (ms)",
          { labels: recent.map((r) => timeLabel.format(new Date(r.checked_at))), note,
            datasets: [{ label: "ms", data: recent.map((r) => r.response_time_ms) }] }, "line"),
        NV.chart("Availability by day (%)",
          { labels: availability.series.map((s) => s.day.slice(5)), note,
            datasets: [{ label: "%", data: availability.series.map((s) => s.availability_pct) }] },
          "line", { max: 100, min: 50 })),
      panel("Period comparison", NV.simpleTable(
        ["Period", "Availability", "Average response", "Checks", "Failed", "Errors", "Coverage"],
        [["Current", now], ["Previous", before]].map(([label, p]) => [
          h("div", {}, label, h("span", { class: "sub" }, `${p.from} to ${p.to}`)),
          show(p.availability_pct, "%"), show(p.average_response_ms, " ms"), p.checks, p.failed, p.errors,
          show(p.coverage_pct, "%")]))),
      h("div", { class: "grid-2" },
        panel("Events and previous failures", NV.simpleTable(["When", "Event", "Source", "Incident"],
          events.results.map((e) => [when(e.occurred_at),
            h("div", {}, status(e.kind, e.kind_label), h("span", { class: "sub" }, e.detail)),
            NV.sourceTag(e.source),
            e.incident ? link(`/incidents/${e.incident}/`, e.incident_reference) : "—"]),
          "No status changes recorded.")),
        panel("Latest checks", NV.simpleTable(["When", "Result", "Response", "Packet loss", "Source"],
          records.results.slice(0, 15).map((r) => [when(r.checked_at),
            h("div", {}, status(r.outcome, r.outcome === "failure" ? "No response" : NV.titleCase(r.outcome)),
              r.error ? h("span", { class: "sub" }, r.error) : null),
            r.response_time_ms === null ? "—" : `${r.response_time_ms} ms`,
            r.packet_loss_pct === null ? (lossMeasured ? "—" : "Not measured") : `${r.packet_loss_pct}%`,
            NV.sourceTag(r.source)]), "No checks recorded yet."))));
  }
  await load();
});
