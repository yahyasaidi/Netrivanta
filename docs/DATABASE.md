# Database design

PostgreSQL. Times are stored in UTC and shown in `DISPLAY_TIME_ZONE`.

```mermaid
erDiagram
    USER ||--o{ SITE : "responsible for"
    USER ||--o{ NETWORK_DEVICE : "assigned"
    SITE ||--o{ NETWORK_DEVICE : contains
    NETWORK_DEVICE ||--|| MONITORING_CONFIG : has
    NETWORK_DEVICE ||--o{ MONITORING_RECORD : measured
    NETWORK_DEVICE ||--o{ DAILY_MONITORING_SUMMARY : summarised
    NETWORK_DEVICE ||--o{ MONITORING_EVENT : changed
    NETWORK_DEVICE ||--o{ INCIDENT : affected
    NETWORK_DEVICE ||--o{ MAINTENANCE : serviced
    NETWORK_DEVICE ||--o{ INTERVENTION : worked_on
    INCIDENT ||--o{ INCIDENT_NOTE : has
    INCIDENT ||--o{ INTERVENTION : "may link"
    MAINTENANCE ||--o{ INTERVENTION : "may link"
    MONITORING_EVENT }o--o| INCIDENT : raised
    USER ||--o{ INCIDENT : "reports / is assigned"
    USER ||--o{ MAINTENANCE : "is assigned"
    USER ||--o{ INTERVENTION : performs
    USER ||--o{ NOTIFICATION : receives
    USER ||--o{ ACTIVITY_LOG : acts
```

| Table | Purpose | Notable rules |
|---|---|---|
| `accounts_user` | Account and role | Case-insensitive unique username. |
| `inventory_site` | Location | Case-insensitive unique reference. Status active/archived. |
| `inventory_networkdevice` | Equipment | Case-insensitive unique asset reference. Unique management IP per site among active devices (partial unique constraint). Never deleted; `is_active` and `deactivated_at`. |
| `monitoring_monitoringconfig` | Per-device monitoring settings and engine counters | One per device. Partial index on `next_check_at` where enabled, used to find due devices. |
| `monitoring_monitoringrecord` | One measurement | Has `source` (simulated/snmp) and `outcome` (success/failure/error). Indexed by device and time. Kept 30 days by default. |
| `monitoring_dailymonitoringsummary` | One row per device, day and source | Unique together. Counts and response-time sums. Kept 365 days. |
| `monitoring_monitoringevent` | Offline, recovered, degraded, suppressed | Linked to the incident when there is one. |
| `incidents_incident` | Problem record | Partial unique index: **at most one active automatic incident per device**. Check constraints: an assigned or in-progress incident needs a technician; a resolved or closed one needs a resolution and a resolved time. |
| `incidents_incidentnote` | Notes and system timeline | `kind` note or system. |
| `maintenance_maintenance` | Planned work | `scheduled_end` computed from start and estimate. Check constraints: scheduled, in-progress and completed tasks need a date and a technician; a completed task needs a completion time and the work performed. |
| `maintenance_intervention` | What a technician did | Optional links to incident and maintenance. |
| `notifications_notification` | Per-user messages | Unique `(recipient, dedupe_key)` where a key is set, so reminders are sent once. Partial index on unread. |
| `core_activitylog` | Audit trail | Actor may be empty for system actions. |

## Retention

Raw records older than `MONITORING_RAW_RETENTION_DAYS` are removed after their days have been summarised into `dailymonitoringsummary`. The roll-up is idempotent (an upsert). Availability queries read summaries for old days and raw records for recent days, so long periods stay cheap. The worker runs this about hourly.
