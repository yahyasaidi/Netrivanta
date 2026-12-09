# API reference

Base path `/api/v1/`. JSON only. Authentication is the Django session cookie; unsafe methods need the `X-CSRFToken` header (the value of the `csrftoken` cookie). Lists are paginated: `?page=`, `?page_size=` (default 25, maximum 100) and return `{count, next, previous, results}`. Most lists accept `?search=` and `?ordering=field` or `?ordering=-field`.

| Status | Meaning |
|---|---|
| 400 | Invalid input. Body is `{field: [messages]}`. |
| 401/403 | Not signed in, or the role may not do this. |
| 404 | The record does not exist **or is outside your scope** (for example a technician asking for another technician's incident). |
| 405 | Method not supported (devices and sites cannot be deleted). |
| 409 | The request is valid but the record's state does not allow it (`{"detail": "..."}`). |

Password hashes and SNMP secrets never appear in any response. The machine-generated schema is in `openapi.yaml`; it lacks the endpoints marked † below, which are hand-written views.

Roles: **A** administrator, **S** supervisor, **T** technician. "Scoped" means technicians only see records tied to devices assigned to them.

## Account

| Method and path | Who | Notes |
|---|---|---|
| `GET/PATCH me/` | all | Own profile. Role cannot be changed here. |
| `POST me/password/` | all | `{current_password, new_password}` → 204. |
| `GET technicians/` | A, S | `[{id, display_name, role}]` for assignment lists. |
| `GET/POST users/`, `GET/PATCH users/{id}/` | A | Fields: id, username, first_name, last_name, display_name, email, phone, role, is_active, last_login, date_joined, password (write-only). Filters role, is_active. |
| `POST users/{id}/activate/`, `.../deactivate/` | A | Deactivation returns the person's open work to the queue. You cannot deactivate yourself. |
| `GET activity/` | A | Audit trail. Filters action, target_type. |

## Inventory

| Method and path | Who | Notes |
|---|---|---|
| `GET/POST sites/`, `GET/PATCH sites/{id}/` | read all, write A | Filters status, responsible_technician. |
| `POST sites/{id}/transfer-devices/` | A | `{target_site}` → `{moved}`. 409 on IP clash or archived target. |
| `POST sites/{id}/archive/` | A | 204. 409 while active devices remain. |
| `GET/POST devices/`, `GET/PATCH devices/{id}/` | read scoped, write A | Filters site, category, status, criticality, assigned_technician, is_active, provider. `search` matches name, asset reference, IP. |
| `POST devices/{id}/deactivate/`, `.../reactivate/` | A | Keeps history. Reactivation leaves monitoring disabled. |
| `GET devices/{id}/history/` | scoped | Timeline `[{at, type, title, detail, link}]`. |

Device fields: id, name, asset_reference, category, management_ip, manufacturer, model, serial_number, site, physical_location, installation_date, description, assigned_technician, criticality, status, last_success_at, provider, monitoring_enabled, is_active, deactivated_at, plus read-only labels and names.

## Monitoring

| Method and path | Who | Notes |
|---|---|---|
| `GET/PATCH devices/{id}/monitoring/config/` | read scoped, write A | enabled, provider, snmp_credential (a **name**), interval_seconds (30–86400), failure_threshold, recovery_threshold, latency_warning_ms, loss_warning_pct, auto_incident. Read-only: scenario, consecutive_failures, last_check_at, next_check_at, last_error. |
| `GET devices/{id}/monitoring/records/` | scoped | Filters outcome, source, hours. Each row: checked_at, source, outcome (success/failure/error), response_time_ms, packet_loss_pct (null = not measured), error. |
| `GET devices/{id}/monitoring/events/` | scoped | Status changes: offline, recovered, degraded, suppressed, with the linked incident. |
| `GET devices/{id}/monitoring/availability/?days=&source=` † | scoped | `{source, current, previous, series, outages_last_30_days, recurring_problem}`. `availability_pct` is `null`, not 0, when there is no data. |
| `POST devices/{id}/simulate/` † | A | `{scenario, run_checks (0–10)}`. 404 when `SIMULATION_CONTROLS_ENABLED` is off. |

## Incidents

| Method and path | Who | Notes |
|---|---|---|
| `GET incidents/`, `GET incidents/{id}/` | scoped | Filters status, severity, priority, site, device, assigned_to, source, active. Detail adds `notes` and `allowed_actions`. |
| `POST incidents/` | A, T | `{device, title, description, severity?, priority?}`. Supervisors cannot create. |
| `PATCH incidents/{id}/` | A, S | title, description, severity, priority. Not when closed. |
| `POST incidents/{id}/assign/` | A, S | `{technician}` or `null` to unassign. |
| `POST incidents/{id}/transition/` | see below | `{action, resolution?}`. |
| `POST incidents/{id}/notes/` | A, S, assigned T | `{body}`. Not when closed. |

Transitions: `start` (Assigned → In progress), `resolve` (In progress → Resolved, needs `resolution`), `reopen` (Resolved → In progress/Open), `close` (Resolved → Closed). Start and resolve belong to the assigned technician or an administrator; supervisors can close, reopen, assign, note and edit.

## Maintenance and interventions

| Method and path | Who | Notes |
|---|---|---|
| `GET maintenance/`, `GET maintenance/{id}/` | scoped | Filters status, maintenance_type, device, site, assigned_to, `view=upcoming|overdue|completed`. |
| `POST maintenance/`, `PATCH maintenance/{id}/` | A | A task with a date and a technician is *Scheduled*, otherwise *Planned*. 409 if the device or technician is already booked in that window. |
| `POST maintenance/{id}/transition/` | assigned T, A (cancel: A) | `{action: start|complete|cancel, work_performed?}`. |
| `GET/POST interventions/`, `GET/PATCH interventions/{id}/` | read scoped; write A, T | Supervisors read only. Technicians edit only their own. Cannot be dated in the future. A linked incident or task must belong to the same device. |

## Dashboards and reports

| Method and path | Notes |
|---|---|
| `GET dashboard/summary/` † | Different shape per role (`role` field says which). |
| `GET dashboard/charts/{name}/?source=` † | `device-status`, `availability`, `response-time`, `incident-severity`, `incident-status`, `maintenance`. Returns `{labels, datasets[{label, data}], keys?, note}`. |
| `GET reports/{type}/` † | Types: inventory, monitoring, availability, incidents, maintenance, interventions, sites. Query: date_from, date_to, site, category, status, source. Add `export=csv` for a download. Returns `{title, columns, rows, total, truncated, note, date_from, date_to}`; at most 1000 rows in JSON, all rows in CSV. CSV cells that start with `=`, `+`, `-` or `@` are prefixed to defuse spreadsheet formulas. |

## Notifications

`GET notifications/` (filters kind, unread), `GET notifications/unread-count/` → `{unread}`, `POST notifications/{id}/read/`, `POST notifications/read-all/`. Always limited to the signed-in user.
