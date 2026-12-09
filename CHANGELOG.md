# Changelog

All notable changes to this project will be documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

---

## [1.0.0] — 2026-12-09

Initial public release.

### Added

**Accounts**
- Custom user model with three roles: Administrator, Supervisor, Network technician.
- Login lockout after five failed attempts per username/IP pair (15-minute cooldown, via django-axes).
- Password reset by email.
- Administrator-managed accounts: create, activate, deactivate.
- Case-insensitive unique username constraint.

**Inventory**
- Sites with reference codes, addresses, responsible technician and active/archived status.
- Network devices: router, switch, server, access point, firewall, other. Fields include management
  IP, asset reference, criticality, assigned technician and installation date.
- Duplicate asset reference and duplicate management IP per site are refused at the database level.
- Devices are deactivated, never deleted. Site transfer with IP-clash protection.

**Monitoring**
- Monitoring worker (`manage.py run_monitor`) with configurable interval, failure threshold and
  recovery threshold per device.
- Simulated provider: five scenarios (stable, down, recovering, slow, intermittent).
- Optional SNMP provider (read-only `sysUpTime` GET; disabled by default).
- Status rules as a pure function (`apps/monitoring/status.py`): Online, Offline, Warning, Unknown.
- Monitoring records with 30-day raw retention and daily roll-ups kept for one year.
- Availability figures, response-time trends, recurring-problem detection, period comparison.
- `SKIP LOCKED` worker so multiple processes can run without double-checking devices.

**Incidents**
- Automatic incident creation on device outage; automatic resolution on recovery when unassigned.
- One active automatic incident per device enforced by a partial unique database constraint.
- Manual incident creation for Administrators and Technicians.
- Full lifecycle: Open → Assigned → In progress → Resolved → Closed.
- Investigation notes and system timeline entries.

**Maintenance**
- Preventive and corrective task planning with overlap protection for device and technician.
- Lifecycle: Planned → Scheduled → In progress → Completed / Cancelled.
- Overdue detection, 24-hour reminder notifications.
- In-progress maintenance suppresses automatic incidents for the affected device.

**Interventions**
- Technician work records with outcomes: resolved, partially resolved, unresolved, escalated.
- Optional links to an incident or a maintenance task.

**Dashboards**
- Role-specific summary and six chart endpoints: device status, availability, response time,
  incident severity, incidents by status, maintenance activity.

**Reports**
- Seven report types: inventory, monitoring, availability, incidents, maintenance, interventions,
  site performance.
- Date, site, category and status filters; JSON (up to 1000 rows) and CSV export.
- CSV cells starting with `=`, `+`, `-` or `@` are prefixed to neutralise spreadsheet formulas.

**Notifications**
- Per-user in-app notifications with read/unread state and deduplication by key.

**Activity log**
- Append-only audit trail visible to administrators.

**API**
- JSON API under `/api/v1/` with session authentication and CSRF.
- OpenAPI schema at `/api/v1/schema/` (administrator only); generated file at `docs/openapi.yaml`.

**Infrastructure**
- Docker Compose stack: PostgreSQL 17, Gunicorn web server, monitoring worker.
- Content-Security-Policy middleware (`script-src 'self'; style-src 'self'`).
- Bootstrap 5 and Chart.js vendored under `static/vendor/` with their licences.
- 185 pytest tests covering access control, validation, the status rules, the monitoring engine,
  incidents, maintenance, reports, dashboards and notifications.

**Demo**
- `seed_demo` management command: 4 accounts, 4 sites, 16 devices, ~7 days of simulated history.
