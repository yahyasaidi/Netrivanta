# Interview preparation

Written from the actual code. Read the code it points to; an interviewer will ask you to show it. Be ready to say plainly what is simulated and what is not.

## Part 1: Explaining the project

**1. What problem does it solve?**
Small IT teams track equipment in spreadsheets, hear about failures from users, and lose maintenance history. NETRIVANTA keeps an inventory, checks statuses on a schedule, turns outages into incidents, plans maintenance and records interventions. It is a portfolio project, not a product, and the data is simulated unless SNMP is configured.

**2. Why Django?**
It gives authentication, an ORM with migrations, forms/validation and security defaults (CSRF, password hashing, clickjacking and XSS protections) out of the box, so the effort goes into the domain. DRF adds serializers and permissions for the JSON API. I did not install the Django admin because it edits models directly and would skip the rules in the service layer.

**3. Why PostgreSQL?**
I use features SQLite lacks or handles differently: partial unique indexes (one active automatic incident per device; unique IP per site among active devices), check constraints, `SELECT … FOR UPDATE SKIP LOCKED` for the worker, and concurrent access from two processes. Rules that matter live in the database as well as in code.

**4. How is the project structured?**
One app per domain (inventory, monitoring, incidents, maintenance, notifications, reports, dashboard, accounts, core). Inside each: models, services (rules), selectors (scoped reads), api (serializers and thin views). Views never hold business logic.

**5. How do the roles work?**
Administrator manages everything. Supervisor reads everything and manages incidents (assign, close, reopen, note) but cannot create or work them. Technician sees and works only records on devices assigned to them. Scope is enforced by selectors (out-of-scope records return 404), actions by services (403).

**6. How does the monitoring engine work?**
A worker finds devices whose `next_check_at` has passed, reserves them, measures them in threads through a provider, then stores each result in its own transaction. A pure function `next_state` decides the status from counters and thresholds. Events, incidents and notifications follow from the transition.

**7. How are simulated devices represented?**
They are ordinary `NetworkDevice` rows with a `MonitoringConfig` whose provider is `simulated` and a `scenario` (stable, down, recovering, slow, intermittent). The simulated provider turns the scenario into a measurement. The result is stored with `source="simulated"`, and the interface labels it.

**8. How are records stored?**
Each check is a `MonitoringRecord` (device, time, source, outcome, response time, packet loss, error). Completed days are rolled up into `DailyMonitoringSummary`; raw rows are deleted after 30 days.

**9. How are incidents generated?**
When a device reaches Offline (three consecutive failures by default) and auto-incident is on, `handle_device_down` reuses an active incident, reopens a very recent one, or creates a new automatic incident with severity from the device's criticality.

**10. How do you prevent duplicate incidents?**
Three layers: the service looks for an active incident first; an outage is flagged `outage_handled` so continued failures do nothing; and a partial unique index in PostgreSQL makes a second active automatic incident for the same device impossible. A test attempts the insert and expects an `IntegrityError`.

**11. How does maintenance work?**
Admins plan a task. With a date and a technician it is Scheduled; otherwise Planned. The service refuses overlapping bookings for the same device or technician (it locks both rows first). The technician starts and completes it, writing what was done. Overdue tasks are computed, reminders go out 24 hours before, and an in-progress task suppresses incidents for that device.

**12. How is data protected?**
Passwords use Django's hashers; minimum length 10 and common-password checks; five failed logins lock the account/IP pair for 15 minutes (django-axes); sessions last 8 hours with HttpOnly, SameSite cookies; CSRF on every unsafe request; a strict CSP with no inline script; output is inserted as text; CSV exports neutralise spreadsheet formulas; secrets come from the environment; SNMP credentials are never stored in the database or returned by the API.

**13. How is it tested?**
185 pytest tests against PostgreSQL: access control per role, validation, the status rules in isolation, the engine end to end (including race-prone paths like duplicate incidents), workflows with invalid transitions, retention, reports and CSV. No browser tests are in the repository. I drove the interface with scripted Chromium sessions by hand.

**14. What would you improve for production?**
Real providers (ICMP, TCP, verified SNMP), alert delivery by email or chat, a process supervisor or a proper job runner if scale demands it, browser tests in CI, metrics and structured logging, backups, a reverse proxy with TLS, two-factor authentication, and load testing of the worker.

## Part 2: Technical questions

1. **Why services and selectors instead of fat views or model methods?** Views then only translate HTTP; rules are testable without HTTP; reads that depend on the user's role are in one place so no endpoint forgets the scope.
2. **Why do technicians get 404, not 403, for others' records?** A 403 confirms the record exists. 404 leaks nothing.
3. **What is `SKIP LOCKED` for?** Two workers can run; each locks different due devices and skips rows another has locked, so no device is checked twice at once.
4. **Why not hold the transaction while measuring?** A timeout of several seconds would keep row locks and a connection busy. Measurement happens outside transactions; only storing is transactional.
5. **How do you stop a status from flapping?** Thresholds: three failures to go Offline, two successes to recover; one failed probe only gives Warning.
6. **Why is Unknown computed rather than stored?** If the worker dies nothing updates the row. Computing from the last check time means the screen cannot show a stale Online.
7. **What does an `error` outcome mean and why ignore it?** The check itself could not run (misconfiguration, SNMP disabled). It says nothing about the device, so it neither fails nor heals it, but it is stored and shown.
8. **How does availability handle days with no data?** It returns `null` ("No data"), never 0%, and charts show a gap. A coverage figure shows how many expected checks actually ran.
9. **How do you avoid double-booking maintenance?** The service locks the device row and the technician row, then queries for overlapping scheduled/in-progress tasks. Back-to-back is allowed.
10. **Where could a race still exist?** Two admins editing the same incident rapidly: services lock the row (`select_for_update`) and re-read state, so the second sees the new state and gets a 409.
11. **How do you prevent XSS?** API data is placed with `textContent`; the CSP forbids inline and third-party scripts; Django escapes templates.
12. **How is SNMP made safe?** Disabled by default; an allow-list of networks checked before any packet; credentials only from environment variables; read-only GET of one OID; timeout and retries; errors recorded, not raised. No discovery code exists.
13. **What is not verified?** The SNMP network call against a real agent, and the Docker build. Say so.
14. **Why vendor Bootstrap and Chart.js?** The CSP allows only same-origin scripts and styles, and the app works offline and without a CDN.
15. **How would you scale the worker?** Several `run_monitor` processes already coexist thanks to `SKIP LOCKED`. Beyond hundreds of devices, move checks to async I/O or a job system and batch writes.

## Part 3: Study list before an interview

- Read `apps/monitoring/status.py`, then `services.apply_result`, then `incidents/services.handle_device_down`. You should be able to narrate an outage from first failure to resolution.
- Be able to explain every constraint in `docs/DATABASE.md`.
- Run the demo, open the monitoring page of a device, use the simulation controls and watch the incident appear.
- Prepare an honest answer to "what is real here?": the workflow, rules, API, permissions and data model are real; the measurements are generated unless you point SNMP at your own equipment.
