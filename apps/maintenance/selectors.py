from django.db.models import Q
from django.utils import timezone

from apps.inventory.selectors import permitted_device_ids

from .models import ACTIVE_MAINTENANCE, Intervention, Maintenance


def maintenance_for(user):
    queryset = Maintenance.objects.select_related("device", "site", "assigned_to")
    if user.is_technician:
        queryset = queryset.filter(
            Q(assigned_to=user) | Q(device_id__in=permitted_device_ids(user))
        )
    return queryset


def overdue(queryset):
    return queryset.filter(status__in=ACTIVE_MAINTENANCE, scheduled_end__lt=timezone.now())


def upcoming(queryset):
    return queryset.filter(status__in=ACTIVE_MAINTENANCE, scheduled_end__gte=timezone.now())


def interventions_for(user):
    queryset = Intervention.objects.select_related(
        "technician", "device", "device__site", "incident", "maintenance"
    )
    if user.is_technician:
        queryset = queryset.filter(
            Q(technician=user) | Q(device_id__in=permitted_device_ids(user))
        )
    return queryset
