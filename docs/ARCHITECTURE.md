# Architecture and decisions

## Shape of the system

A modular Django monolith with two processes that share one PostgreSQL database:

- **web**: Django + DRF behind Gunicorn. Serves page shells and the JSON API.
- **monitor**: `manage.py run_monitor`. Claims due devices, measures them with a provider, stores results through the same service code the web process uses.

A queue (Celery, Redis) was left out on purpose. The database already provides what the worker needs: row locks with `SKIP LOCKED` to claim work, and `next_check_at` as the schedule. One less moving part to explain, run and break.

## Layers inside each app

| File | Responsibility |
|---|---|
| `models.py` | Tables, constraints, simple properties. |
| `services.py` | Every state change and business rule (transitions, permissions on actions, overlap checks, incident creation). Runs inside transactions. |
| `selectors.py` | Reads, already scoped to what a role may see. |
| `api/` | Serializers (input validation, output shape) and thin views. |

Rules are called explicitly from services rather than hidden in Django signals. The only signals are login/logout audit entries. A reader can follow "what happens when a device goes offline" by reading `monitoring/services.py::apply_result` top to bottom.

## Permissions

Enforced in two server-side places and never in the browser:

1. **Scope.** Selectors filter querysets, so a technician cannot even learn another technician's records exist (404, not 403).
2. **Action.** Services check the role for each action (`may()` for incidents, `_require_admin` / `_require_worker` for maintenance). Services raise `PermissionDenied`, which becomes 403.

The browser hides buttons using `allowed_actions` returned by the API. That is convenience only; the tests call the API directly to prove the server refuses.

## Monitoring engine

```
claim_due_checks   (transaction: lock rows, push next_check_at forward)
measure            (threads, outside any transaction: network happens here)
apply_result       (transaction per device: lock config, store record, run next_state, act)
```

Holding a database transaction open during a network timeout would block other work, so measuring and storing are separate. `apply_result` locks the device's config row, which serialises two results for the same device.

`next_state` is a pure function of (current counters, thresholds, outcome). No database, no clock. That is why the status rules have fast unit tests.

Choices worth knowing:

- Three failures before *Offline* avoids alerting on one lost probe. Two successes before *Online* avoids flapping.
- A check that could not run (`error`, e.g. SNMP disabled) is stored but changes nothing and does not count as a failure or a success.
- A failure while recovering returns the device to *Offline*: the outage is not over.
- Failures from an outage that just ended do not make the device look "intermittent" afterwards (the failure window is reset on recovery).
- *Unknown* is computed, not stored: a device not checked for three intervals is shown Unknown, so a dead worker cannot leave a stale "Online" on screen.
- While a maintenance task is in progress on a device, an outage creates a *suppressed* event instead of an incident.

## Incidents from monitoring

When a device goes offline: reuse an active incident if one exists; otherwise reopen an automatic incident resolved within the last 30 minutes (a flapping link should not create a new ticket each time); otherwise create one. The database enforces "one active automatic incident per device" with a partial unique index, so even a race cannot create two.

On recovery: if nobody has taken the incident (still *Open*), the system resolves it. If a technician is assigned, the incident stays and gets a note asking them to confirm, because a person may still need to check the cause.

## Data retention

Raw checks are the biggest table. After a day is complete it is summarised into one row per device, day and source. Raw rows older than 30 days are then deleted; summaries stay a year. Availability reads summaries for old days and raw rows for recent days, and the numbers agree because both come from the same counting rules.

## Front end

Templates only render the shell (navigation, role, time zone). Each page has one JavaScript file that calls the API and builds the DOM. Data is inserted with `textContent`, never `innerHTML`, which together with the Content-Security-Policy (`script-src 'self'`) removes the usual stored-XSS routes. Shared behaviour (tables with filters, sorting and paging, dialogs with field-level errors, loading/error/empty states, charts) lives in `static/js/core.js`.

## What was deliberately not built

Django admin (it would bypass the service rules), Celery/Redis, a JavaScript framework or bundler, WebSockets (pages refresh on a timer), network discovery of any kind.
