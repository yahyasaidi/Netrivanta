from django.db.models import Q

from apps.inventory.selectors import permitted_device_ids

from .models import Incident


def incidents_for(user):
    queryset = Incident.objects.select_related("device", "site", "assigned_to", "reported_by")
    if user.is_technician:
        queryset = queryset.filter(
            Q(assigned_to=user) | Q(reported_by=user) | Q(device_id__in=permitted_device_ids(user))
        )
    return queryset


def allowed_actions(user, incident) -> list[str]:
    """What this user may do now. The services enforce the same rules."""
    from .services import TRANSITIONS, may

    actions = [
        name for name, rule in TRANSITIONS.items()
        if incident.status in rule["from"] and may(user, incident, name)
    ]
    if incident.status in ("open", "assigned", "in_progress") and may(user, incident, "assign"):
        actions.append("assign")
    if incident.status != "closed" and may(user, incident, "note"):
        actions.append("note")
    if incident.status != "closed" and may(user, incident, "edit"):
        actions.append("edit")
    return actions
