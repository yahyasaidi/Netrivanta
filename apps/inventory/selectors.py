"""Role-scoped device and site queries.

Every view and report that touches devices or sites goes through here.
Keeping the scoping rules in one place means they can't be forgotten in
a view, and testing them doesn't require touching HTTP at all.

A technician can see a device if any of these is true:
  1. It is directly assigned to them.
  2. It is at a site where they are the responsible technician.
  3. They have an active incident assigned to them for that device.
  4. They have an active maintenance task assigned to them for that device.

The nice consequence of rules 3 and 4 is that a technician automatically
gains access to a device the moment an administrator assigns work on it to
them — no manual step required.
"""

from django.db.models import Case, CharField, F, Q, Value, When
from django.utils import timezone

from .models import DeviceStatus, NetworkDevice, Site


def permitted_device_ids(user):
    """Return pk values for every device this technician is allowed to see.

    Returned as a values queryset so it can be used in .filter(pk__in=...)
    without pulling entire device rows into memory.
    """
    from apps.incidents.models import Incident, IncidentStatus
    from apps.maintenance.models import ACTIVE_MAINTENANCE, Maintenance

    # Devices where this technician has an active incident assigned to them.
    incident_devices = Incident.objects.filter(assigned_to=user).exclude(
        status=IncidentStatus.CLOSED
    ).values("device_id")

    # Devices where this technician has an active maintenance task.
    maintenance_devices = Maintenance.objects.filter(
        assigned_to=user, status__in=ACTIVE_MAINTENANCE
    ).values("device_id")

    return NetworkDevice.objects.filter(
        Q(assigned_technician=user)
        | Q(site__responsible_technician=user)
        | Q(pk__in=incident_devices)
        | Q(pk__in=maintenance_devices)
    ).values("pk")


def with_effective_status(queryset):
    """Annotate a device queryset with current_status.

    This is the SQL equivalent of NetworkDevice.effective_status. By doing
    it in the database rather than in Python, we can filter and sort by
    status without loading every device into memory first — which matters
    on the device list page where status is one of the most common filters.

    The logic: if monitoring is enabled and stale_after hasn't passed yet,
    use the stored status. Otherwise, show Unknown.
    """
    fresh = Q(monitoring__enabled=True, monitoring__stale_after__gte=timezone.now())
    return queryset.annotate(
        current_status=Case(
            When(fresh, then=F("status")),
            default=Value(DeviceStatus.UNKNOWN),
            output_field=CharField(),
        )
    )


def devices_for(user):
    """All devices this user may see, with current_status annotated."""
    queryset = NetworkDevice.objects.select_related("site", "assigned_technician", "monitoring")
    if user.is_technician:
        queryset = queryset.filter(pk__in=permitted_device_ids(user))
    return with_effective_status(queryset)


def sites_for(user):
    """All sites this user may see.

    Administrators and supervisors see everything. Technicians see sites
    where they are the responsible technician, plus any site that contains
    at least one device they can access — so the site list is never empty
    just because a technician's access comes through an incident or task
    rather than a direct assignment.
    """
    queryset = Site.objects.select_related("responsible_technician")
    if user.is_technician:
        visible = NetworkDevice.objects.filter(pk__in=permitted_device_ids(user)).values("site_id")
        queryset = queryset.filter(Q(pk__in=visible) | Q(responsible_technician=user))
    return queryset
