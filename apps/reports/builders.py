"""Seven operational reports. Each is scoped by role and built from stored records."""

from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import Count, Q
from django.utils import timezone

from apps.incidents.models import ACTIVE_INCIDENT
from apps.incidents.selectors import incidents_for
from apps.inventory.selectors import devices_for, sites_for
from apps.maintenance.selectors import interventions_for, maintenance_for
from apps.monitoring.models import EventKind, MonitoringEvent, Provider
from apps.monitoring.selectors import Totals, coverage_pct, totals_by
from apps.monitoring.services import start_of_day


@dataclass
class Filters:
    date_from: date
    date_to: date
    site: int | None = None
    category: str = ""
    status: str = ""
    source: str = Provider.SIMULATED


def local(value) -> str:
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M") if value else ""


def blank(value):
    return "" if value is None else value


def within(queryset, field: str, filters: Filters):
    return queryset.filter(**{
        f"{field}__gte": start_of_day(filters.date_from),
        f"{field}__lt": start_of_day(filters.date_to + timedelta(days=1)),
    })


def scoped_devices(user, filters: Filters, apply_status=True):
    queryset = devices_for(user).order_by("site__name", "name")
    if filters.site:
        queryset = queryset.filter(site_id=filters.site)
    if filters.category:
        queryset = queryset.filter(category=filters.category)
    if apply_status and filters.status:
        queryset = queryset.filter(current_status=filters.status)
    return queryset


def inventory(user, f: Filters):
    columns = ["Asset reference", "Name", "Category", "Site", "Management IP", "Manufacturer",
               "Model", "Serial number", "Installed", "Technician", "Current status", "Active"]
    rows = [
        [d.asset_reference, d.name, d.get_category_display(), d.site.name, d.management_ip,
         d.manufacturer, d.model, d.serial_number, str(d.installation_date or ""),
         d.assigned_technician.display_name if d.assigned_technician else "",
         d.current_status, "Yes" if d.is_active else "No"]
        for d in scoped_devices(user, f)
    ]
    return columns, rows


def availability(user, f: Filters):
    columns = ["Asset reference", "Device", "Site", "Source", "Successful", "Failed",
               "Check errors", "Availability %", "Coverage %"]
    devices = list(scoped_devices(user, f))
    grouped = totals_by([d.pk for d in devices], f.source, f.date_from, f.date_to, "device_id")
    rows = []
    for d in devices:
        values = grouped.get(d.pk)
        if values is None:
            continue
        rows.append([
            d.asset_reference, d.name, d.site.name, f.source, values.ok, values.failed,
            values.errors, blank(values.availability),
            blank(coverage_pct(values.checks, d.monitoring.interval_seconds,
                               f.date_from, f.date_to)),
        ])
    return columns, rows


def monitoring(user, f: Filters):
    columns = ["Asset reference", "Device", "Site", "Source", "Checks", "Average response ms",
               "Outages", "Recoveries", "Current status", "Last successful check"]
    devices = list(scoped_devices(user, f))
    ids = [d.pk for d in devices]
    grouped = totals_by(ids, f.source, f.date_from, f.date_to, "device_id")
    events = within(
        MonitoringEvent.objects.filter(device_id__in=ids, source=f.source), "occurred_at", f
    ).values("device_id").annotate(
        outages=Count("id", filter=Q(kind=EventKind.OFFLINE)),
        recoveries=Count("id", filter=Q(kind=EventKind.RECOVERED)),
    ).order_by()
    by_device = {row["device_id"]: row for row in events}
    rows = []
    for d in devices:
        values = grouped.get(d.pk)
        if values is None:
            continue
        counts = by_device.get(d.pk, {"outages": 0, "recoveries": 0})
        rows.append([
            d.asset_reference, d.name, d.site.name, f.source, values.checks,
            blank(values.average_response_ms), counts["outages"], counts["recoveries"],
            d.current_status, local(d.last_success_at),
        ])
    return columns, rows


def incidents(user, f: Filters):
    columns = ["Reference", "Title", "Device", "Site", "Severity", "Status", "Origin",
               "Technician", "Created", "Resolved", "Hours to resolve"]
    queryset = within(incidents_for(user), "created_at", f)
    if f.site:
        queryset = queryset.filter(site_id=f.site)
    if f.category:
        queryset = queryset.filter(device__category=f.category)
    if f.status:
        queryset = queryset.filter(status=f.status)
    rows = [
        [i.reference, i.title, i.device.name, i.site.name, i.get_severity_display(),
         i.get_status_display(), i.get_source_display(),
         i.assigned_to.display_name if i.assigned_to else "", local(i.created_at),
         local(i.resolved_at),
         round((i.resolved_at - i.created_at).total_seconds() / 3600, 1) if i.resolved_at else ""]
        for i in queryset
    ]
    return columns, rows


def maintenance(user, f: Filters):
    columns = ["Reference", "Device", "Site", "Type", "Status", "Technician", "Scheduled",
               "Completed", "Overdue", "Work performed"]
    queryset = maintenance_for(user).filter(
        Q(scheduled_for__gte=start_of_day(f.date_from),
          scheduled_for__lt=start_of_day(f.date_to + timedelta(days=1)))
        | Q(scheduled_for__isnull=True)
    )
    if f.site:
        queryset = queryset.filter(site_id=f.site)
    if f.category:
        queryset = queryset.filter(device__category=f.category)
    if f.status:
        queryset = queryset.filter(status=f.status)
    rows = [
        [m.reference, m.device.name, m.site.name, m.get_maintenance_type_display(),
         m.get_status_display(), m.assigned_to.display_name if m.assigned_to else "",
         local(m.scheduled_for), local(m.completed_at), "Yes" if m.is_overdue else "No",
         m.work_performed]
        for m in queryset
    ]
    return columns, rows


def interventions(user, f: Filters):
    columns = ["Reference", "Date", "Technician", "Device", "Site (current)", "Incident",
               "Maintenance", "Problem", "Actions performed", "Outcome"]
    queryset = within(interventions_for(user), "performed_at", f)
    if f.site:
        queryset = queryset.filter(device__site_id=f.site)
    if f.category:
        queryset = queryset.filter(device__category=f.category)
    if f.status:
        queryset = queryset.filter(outcome=f.status)
    rows = [
        [i.reference, local(i.performed_at), i.technician.display_name, i.device.name,
         i.device.site.name, i.incident.reference if i.incident else "",
         i.maintenance.reference if i.maintenance else "", i.problem, i.actions_performed,
         i.get_outcome_display()]
        for i in queryset
    ]
    return columns, rows


def site_performance_rows(user, f: Filters) -> list[dict]:
    sites = sites_for(user).order_by("name")
    if f.site:
        sites = sites.filter(pk=f.site)
    devices = list(scoped_devices(user, f, apply_status=False))
    grouped = totals_by([d.pk for d in devices], f.source, f.date_from, f.date_to, "device_id")
    opened = within(incidents_for(user), "created_at", f)
    results = []
    for site in sites:
        site_devices = [d for d in devices if d.site_id == site.pk]
        combined = Totals()
        for d in site_devices:
            values = grouped.get(d.pk)
            if values:
                combined.ok += values.ok
                combined.failed += values.failed
        results.append({
            "id": site.pk, "reference": site.reference, "name": site.name,
            "devices": sum(1 for d in site_devices if d.is_active),
            "availability_pct": combined.availability,
            "incidents_opened": opened.filter(site=site).count(),
            "incidents_active": incidents_for(user).filter(
                site=site, status__in=ACTIVE_INCIDENT).count(),
            "maintenance_completed": within(
                maintenance_for(user).filter(site=site, status="completed"), "completed_at", f
            ).count(),
        })
    return results


def sites(user, f: Filters):
    columns = ["Reference", "Site", "Active devices", "Availability %", "Incidents opened",
               "Incidents unresolved", "Maintenance completed"]
    rows = [
        [r["reference"], r["name"], r["devices"], blank(r["availability_pct"]),
         r["incidents_opened"], r["incidents_active"], r["maintenance_completed"]]
        for r in site_performance_rows(user, f)
    ]
    return columns, rows


REPORTS = {
    "inventory": ("Device inventory", inventory),
    "monitoring": ("Monitoring", monitoring),
    "availability": ("Availability", availability),
    "incidents": ("Incidents", incidents),
    "maintenance": ("Maintenance", maintenance),
    "interventions": ("Interventions", interventions),
    "sites": ("Site performance", sites),
}
SOURCE_REPORTS = {"monitoring", "availability", "sites"}
