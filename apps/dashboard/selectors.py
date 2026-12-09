"""Dashboard figures and chart data, always computed from stored records.

No pre-aggregated or cached chart state exists — every dashboard request reads
the database directly.  This keeps the data accurate and avoids a cache
invalidation problem, at the cost of a few extra queries per page load.

Each role gets a different summary shape:
  Administrator — full fleet overview, recent activity, open incidents.
  Supervisor    — availability trend, technician workload, completion rate.
  Technician    — their own assigned devices, incidents and upcoming tasks.
"""

from datetime import timedelta

from django.db.models import Count, Q
from django.db.models.functions import TruncWeek
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.core.models import ActivityLog
from apps.incidents.models import ACTIVE_INCIDENT, IncidentStatus
from apps.incidents.selectors import incidents_for
from apps.inventory.models import DeviceStatus, Level
from apps.inventory.selectors import devices_for
from apps.maintenance.models import ACTIVE_MAINTENANCE, MaintenanceStatus
from apps.maintenance.selectors import maintenance_for, overdue, upcoming
from apps.monitoring.models import MonitoringConfig, Provider
from apps.monitoring.selectors import daily_series, day_range, totals
from apps.reports.builders import Filters, site_performance_rows


def _incident(i):
    return {"id": i.pk, "reference": i.reference, "title": i.title, "severity": i.severity,
            "status": i.status, "status_label": i.get_status_display(),
            "device": i.device.name, "updated_at": i.updated_at,
            "assigned_to": i.assigned_to.display_name if i.assigned_to else None}


def _task(m):
    return {"id": m.pk, "reference": m.reference, "device": m.device.name,
            "status": m.status, "status_label": m.get_status_display(),
            "scheduled_for": m.scheduled_for, "is_overdue": m.is_overdue,
            "assigned_to": m.assigned_to.display_name if m.assigned_to else None}


def device_status_counts(user) -> dict:
    counts = dict.fromkeys(DeviceStatus.values, 0)
    rows = devices_for(user).filter(is_active=True).values("current_status").annotate(
        total=Count("id")).order_by()
    for row in rows:
        counts[row["current_status"]] = row["total"]
    return counts


def available_sources(device_ids) -> list[str]:
    """Return the monitoring providers actually in use for these devices.

    This drives the source selector on charts — if no device uses SNMP, the
    SNMP option is not shown.  Falls back to SIMULATED if nothing is enabled.
    """
    used = set(MonitoringConfig.objects.filter(device_id__in=device_ids, enabled=True)
               .values_list("provider", flat=True))
    return [s for s in Provider.values if s in used] or [Provider.SIMULATED]


def availability_by_source(user, days=7) -> list[dict]:
    ids = list(devices_for(user).filter(is_active=True).values_list("pk", flat=True))
    start, end = day_range(days)
    results = []
    for source in available_sources(ids):
        values = totals(ids, source, start, end)
        results.append({"source": source, "days": days, **values.as_dict()})
    return results


def upcoming_maintenance(user, limit=6):
    queryset = upcoming(maintenance_for(user)).filter(scheduled_for__isnull=False)
    return [_task(m) for m in queryset.order_by("scheduled_for")[:limit]]


def last_check_at():
    return (MonitoringConfig.objects.filter(enabled=True, last_check_at__isnull=False)
            .order_by("-last_check_at").values_list("last_check_at", flat=True).first())


def administrator_summary(user) -> dict:
    statuses = device_status_counts(user)
    active = incidents_for(user).filter(status__in=ACTIVE_INCIDENT)
    return {
        "devices": {"total": sum(statuses.values()), **statuses},
        "open_incidents": active.count(),
        "critical_incidents": active.filter(severity=Level.CRITICAL).count(),
        "overdue_maintenance": overdue(maintenance_for(user)).count(),
        "active_incident_list": [_incident(i) for i in active.order_by("-updated_at")[:6]],
        "upcoming_maintenance": upcoming_maintenance(user),
        "recent_activity": [
            {"description": a.description, "at": a.created_at,
             "actor": a.actor.display_name if a.actor else "System"}
            for a in ActivityLog.objects.select_related("actor").exclude(
                action__startswith="auth.")[:8]
        ],
    }


def technician_summary(user) -> dict:
    mine = incidents_for(user).filter(assigned_to=user, status__in=ACTIVE_INCIDENT)
    tasks = maintenance_for(user).filter(assigned_to=user, status__in=ACTIVE_MAINTENANCE)
    devices = devices_for(user).filter(
        Q(assigned_technician=user) | Q(site__responsible_technician=user), is_active=True)
    undocumented = mine.exclude(interventions__technician=user)
    recent = incidents_for(user).filter(assigned_to=user).order_by("-updated_at")[:6]
    return {
        "assigned_devices": devices.count(),
        "device_list": [
            {"id": d.pk, "name": d.name, "site": d.site.name, "status": d.current_status}
            for d in devices.order_by("name")[:10]
        ],
        "assigned_incidents": mine.count(),
        "pending_interventions": undocumented.count(),
        "overdue_maintenance": overdue(tasks).count(),
        "active_incident_list": [_incident(i) for i in mine.order_by("-updated_at")[:6]],
        "pending_intervention_list": [_incident(i) for i in undocumented[:6]],
        "upcoming_maintenance": [
            _task(m) for m in tasks.filter(scheduled_for__isnull=False)
            .order_by("scheduled_for")[:6]
        ],
        "recently_updated": [_incident(i) for i in recent],
    }


def supervisor_summary(user) -> dict:
    active = incidents_for(user).filter(status__in=ACTIVE_INCIDENT)
    since = timezone.now() - timedelta(days=30)
    due = maintenance_for(user).filter(
        scheduled_end__gte=since, scheduled_end__lt=timezone.now()
    ).exclude(status=MaintenanceStatus.CANCELLED)
    completed = due.filter(status=MaintenanceStatus.COMPLETED).count()
    total_due = due.count()
    technicians = User.objects.filter(role=Role.TECHNICIAN, is_active=True).annotate(
        active_incidents=Count("assigned_incidents", distinct=True,
                               filter=Q(assigned_incidents__status__in=ACTIVE_INCIDENT)),
        open_maintenance=Count("maintenance_tasks", distinct=True,
                               filter=Q(maintenance_tasks__status__in=ACTIVE_MAINTENANCE)),
    ).order_by("-active_incidents", "first_name", "username")
    start, end = day_range(30)
    ids = list(devices_for(user).values_list("pk", flat=True))
    source = available_sources(ids)[0]
    return {
        "availability": availability_by_source(user, 30),
        "open_incidents": active.count(),
        "critical_incidents": active.filter(severity=Level.CRITICAL).count(),
        "unassigned_incidents": active.filter(status=IncidentStatus.OPEN).count(),
        "critical_incident_list": [
            _incident(i) for i in active.filter(severity=Level.CRITICAL)[:6]],
        "maintenance_completion": {
            "completed": completed, "due": total_due,
            "pct": round(100 * completed / total_due, 1) if total_due else None,
        },
        "technician_workload": [
            {"name": t.display_name, "active_incidents": t.active_incidents,
             "open_maintenance": t.open_maintenance}
            for t in technicians
        ],
        "site_performance_source": source,
        "site_performance": site_performance_rows(user, Filters(start, end, source=source)),
    }


SUMMARIES = {
    Role.ADMINISTRATOR: administrator_summary,
    Role.TECHNICIAN: technician_summary,
    Role.SUPERVISOR: supervisor_summary,
}


def summary(user) -> dict:
    return {"role": user.role, "last_check_at": last_check_at(), **SUMMARIES[user.role](user)}


# -------------------------------------------------------------------- charts

def _source_note(source):
    return "Simulated measurements" if source == Provider.SIMULATED else "SNMP measurements"


def chart_device_status(user, source):
    """Bar chart: how many devices are in each status right now."""
    counts = device_status_counts(user)
    return {"labels": [DeviceStatus(k).label for k in counts], "keys": list(counts),
            "datasets": [{"label": "Devices", "data": list(counts.values())}], "note": ""}


def _series(user, source, field, label):
    ids = list(devices_for(user).values_list("pk", flat=True))
    series = daily_series(ids, source, 14)
    return {"labels": [row["day"].strftime("%d %b") for row in series],
            "datasets": [{"label": label, "data": [row[field] for row in series]}],
            "note": _source_note(source)}


def chart_availability(user, source):
    return _series(user, source, "availability_pct", "Availability %")


def chart_response_time(user, source):
    return _series(user, source, "average_response_ms", "Average response (ms)")


def chart_incident_severity(user, source):
    rows = dict(incidents_for(user).filter(status__in=ACTIVE_INCIDENT)
                .values_list("severity").annotate(total=Count("id")).order_by())
    return {"labels": [label for _, label in Level.choices], "keys": Level.values,
            "datasets": [{"label": "Unresolved incidents",
                          "data": [rows.get(k, 0) for k in Level.values]}], "note": ""}


def chart_incident_status(user, source):
    rows = dict(incidents_for(user).values_list("status").annotate(total=Count("id")).order_by())
    return {"labels": [label for _, label in IncidentStatus.choices],
            "keys": IncidentStatus.values,
            "datasets": [{"label": "Incidents",
                          "data": [rows.get(k, 0) for k in IncidentStatus.values]}], "note": ""}


def chart_maintenance(user, source):
    """Grouped bar chart: maintenance tasks per week for the last 5 weeks and next 2.

    Groups tasks into Completed, Open (active) and Cancelled.
    Uses TruncWeek so tasks fall into the Monday of their scheduled week.
    """
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    weeks = [monday + timedelta(weeks=offset) for offset in range(-5, 3)]
    rows = (maintenance_for(user).filter(scheduled_for__isnull=False)
            .annotate(week=TruncWeek("scheduled_for")).values("week", "status")
            .annotate(total=Count("id")).order_by())
    table = {(row["week"].date(), row["status"]): row["total"] for row in rows}
    groups = [("Completed", ["completed"]), ("Open", ACTIVE_MAINTENANCE),
              ("Cancelled", ["cancelled"])]
    return {
        "labels": [w.strftime("%d %b") for w in weeks],
        "datasets": [
            {"label": label,
             "data": [sum(table.get((w, s), 0) for s in statuses) for w in weeks]}
            for label, statuses in groups
        ],
        "note": "Tasks by scheduled week",
    }


CHARTS = {
    "device-status": chart_device_status,
    "availability": chart_availability,
    "response-time": chart_response_time,
    "incident-severity": chart_incident_severity,
    "incident-status": chart_incident_status,
    "maintenance": chart_maintenance,
}


def chart(user, name, source=None):
    ids = list(devices_for(user).values_list("pk", flat=True))
    if source not in Provider.values:
        source = available_sources(ids)[0]
    return CHARTS[name](user, source)
