"""Everything that changes an incident goes through this module.

No view or signal modifies incidents directly — they all call functions here.
That keeps the lifecycle rules in one place and makes them easy to test
without spinning up HTTP machinery.
"""

from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.core.activity import log_activity
from apps.core.exceptions import ConflictError
from apps.inventory.models import Level
from apps.notifications.models import NotificationKind
from apps.notifications.services import managers, notify

from .models import (
    ACTIVE_INCIDENT,
    Incident,
    IncidentNote,
    IncidentSource,
    IncidentStatus,
    NoteKind,
    Priority,
)

S = IncidentStatus

# Maps each action name to the status the incident must currently be in.
TRANSITIONS = {
    "start": {"from": [S.ASSIGNED]},
    "resolve": {"from": [S.IN_PROGRESS]},
    "reopen": {"from": [S.RESOLVED]},
    "close": {"from": [S.RESOLVED]},
}

# When the monitoring engine creates an automatic incident, severity comes from
# the device's criticality level. We use this map to pick a matching priority.
PRIORITY_FOR_SEVERITY = {
    Level.LOW: Priority.LOW, Level.MEDIUM: Priority.MEDIUM,
    Level.HIGH: Priority.HIGH, Level.CRITICAL: Priority.URGENT,
}


def may(user, incident: Incident, action: str) -> bool:
    """Answer the question: can this user do this action on this incident?

    Administrators can do anything.
    Supervisors can assign, close, reopen, add notes and edit — but they can't
    start or resolve an incident (that's the technician's job).
    Technicians can start, resolve, reopen and add notes, but only on incidents
    that are assigned to them specifically.
    """
    if not user.is_active:
        return False
    if user.role == Role.ADMINISTRATOR:
        return True
    mine = incident.assigned_to_id == user.pk
    if user.role == Role.SUPERVISOR:
        return action in {"assign", "close", "reopen", "note", "edit"}
    return mine and action in {"start", "resolve", "reopen", "note"}


def _require(user, incident, action):
    if not may(user, incident, action):
        raise PermissionDenied("You are not allowed to do this on this incident.")


def _lock(incident: Incident) -> Incident:
    """Re-fetch the incident with a row lock before making any changes.

    Without this, two simultaneous requests could both read the same status,
    both decide the action is valid, and both commit — leaving the incident
    in a state neither of them intended.
    """
    return Incident.objects.select_for_update(of=("self",)).get(pk=incident.pk)


def _timeline(incident, text, author=None, at=None):
    """Add a system-generated timeline entry to the incident's note history."""
    IncidentNote.objects.create(
        incident=incident, author=author, kind=NoteKind.SYSTEM, body=text,
        created_at=at or timezone.now(),
    )


def _link(incident):
    return f"/incidents/{incident.pk}/"


def _announce(incident, actor, text):
    """Tell the assignee and the reporter that something changed.

    We exclude the actor so they don't get a notification for their own action.
    """
    notify([incident.assigned_to, incident.reported_by], NotificationKind.INCIDENT_STATUS,
           f"{incident.reference}: {text}", _link(incident), exclude=actor)


def _alert_if_critical(incident):
    """Ping all managers if this incident is at critical severity."""
    if incident.severity == Level.CRITICAL:
        notify(managers(), NotificationKind.INCIDENT_CRITICAL,
               f"Critical incident {incident.reference}: {incident.title}", _link(incident))


@transaction.atomic
def create_incident(*, actor, device, title, description, severity=Level.MEDIUM,
                    priority=None) -> Incident:
    """Create a manual incident.

    Supervisors review and manage incidents — they don't create them.
    If no priority is passed, we derive one from the severity.
    """
    if actor.role == Role.SUPERVISOR:
        raise PermissionDenied("Supervisors cannot create incidents.")
    incident = Incident.objects.create(
        device=device, site=device.site, title=title, description=description,
        severity=severity, priority=priority or PRIORITY_FOR_SEVERITY[severity],
        reported_by=actor,
    )
    _timeline(incident, f"Reported by {actor.display_name}.", actor)
    log_activity(actor, "incident.created", incident, f"{incident.reference} created")
    _alert_if_critical(incident)
    return incident


@transaction.atomic
def update_incident(*, actor, incident, **data) -> Incident:
    incident = _lock(incident)
    _require(actor, incident, "edit")
    if incident.status == S.CLOSED:
        raise ConflictError("A closed incident cannot be changed.")
    was_critical = incident.severity == Level.CRITICAL
    for field in ("title", "description", "severity", "priority"):
        if field in data:
            setattr(incident, field, data[field])
    incident.save()
    log_activity(actor, "incident.updated", incident, f"{incident.reference} updated")
    # Only notify if it just became critical — not if it already was.
    if not was_critical:
        _alert_if_critical(incident)
    return incident


@transaction.atomic
def assign_incident(*, actor, incident, technician) -> Incident:
    """Assign or unassign a technician.

    Assigning advances the status from Open to Assigned.
    Passing technician=None unassigns and moves the status back to Open.
    """
    incident = _lock(incident)
    _require(actor, incident, "assign")
    if incident.status not in ACTIVE_INCIDENT:
        raise ConflictError("Only an unresolved incident can be assigned.")
    if technician is None:
        if incident.status != S.ASSIGNED:
            raise ConflictError("Only an assigned incident can be unassigned.")
        incident.assigned_to, incident.status = None, S.OPEN
        incident.save()
        _timeline(incident, f"Unassigned by {actor.display_name}.", actor)
    else:
        if technician.role != Role.TECHNICIAN or not technician.is_active:
            raise ValidationError({"technician": "Choose an active technician."})
        incident.assigned_to = technician
        if incident.status == S.OPEN:
            incident.status = S.ASSIGNED
        incident.save()
        _timeline(incident, f"Assigned to {technician.display_name}.", actor)
        notify([technician], NotificationKind.INCIDENT_ASSIGNED,
               f"{incident.reference} assigned to you: {incident.title}", _link(incident),
               exclude=actor)
    log_activity(actor, "incident.assigned", incident, f"{incident.reference} assignment changed")
    return incident


@transaction.atomic
def transition_incident(*, actor, incident, action: str, resolution: str = "") -> Incident:
    """Move an incident through its lifecycle.

    start   — Assigned → In progress  (the assigned tech or an admin)
    resolve — In progress → Resolved  (requires a resolution description)
    reopen  — Resolved → In progress or Open  (depending on whether someone is assigned)
    close   — Resolved → Closed  (supervisor or admin)
    """
    incident = _lock(incident)
    rule = TRANSITIONS.get(action)
    if rule is None:
        raise ValidationError({"action": "Unknown action."})
    _require(actor, incident, action)
    if incident.status not in rule["from"]:
        raise ConflictError(
            f"Cannot {action} an incident that is {incident.get_status_display().lower()}."
        )
    if action == "start":
        incident.status = S.IN_PROGRESS
    elif action == "resolve":
        if not resolution.strip():
            raise ValidationError({"resolution": "Describe how the incident was resolved."})
        incident.status, incident.resolution = S.RESOLVED, resolution.strip()
        incident.resolved_at = timezone.now()
    elif action == "reopen":
        # If this is an automatic incident being reopened, make sure a newer one
        # hasn't already been opened for the same device in the meantime.
        if incident.source == IncidentSource.AUTOMATIC and _other_active_automatic(incident):
            raise ConflictError("A newer monitoring incident is already open for this device.")
        incident.status = S.IN_PROGRESS if incident.assigned_to_id else S.OPEN
        incident.resolved_at = None
    elif action == "close":
        incident.status, incident.closed_at = S.CLOSED, timezone.now()
    incident.save()
    text = f"{incident.get_status_display()} ({action} by {actor.display_name})."
    _timeline(incident, text, actor)
    log_activity(actor, f"incident.{action}", incident, f"{incident.reference}: {text}")
    _announce(incident, actor, text)
    return incident


@transaction.atomic
def add_note(*, actor, incident, body: str) -> IncidentNote:
    """Add an investigation note.

    Notes can't be added to closed incidents. We also bump updated_at so this
    incident floats to the top of the list after someone adds new information.
    """
    incident = _lock(incident)
    _require(actor, incident, "note")
    if incident.status == S.CLOSED:
        raise ConflictError("A closed incident cannot receive new notes.")
    note = IncidentNote.objects.create(incident=incident, author=actor, body=body)
    incident.save(update_fields=["updated_at"])
    return note


def _other_active_automatic(incident):
    """Check whether a different active automatic incident is already open for this device."""
    return (
        Incident.objects.filter(device=incident.device, source=IncidentSource.AUTOMATIC,
                                status__in=ACTIVE_INCIDENT)
        .exclude(pk=incident.pk)
        .exists()
    )


# -------------------------------------------------- called from the monitoring engine
# These two functions are invoked by apply_result() in monitoring/services.py,
# inside the transaction that holds the device's config row lock.

def handle_device_down(device, *, failures: int, source: str, at) -> Incident:
    """Return the incident that covers this outage, creating one only when truly needed.

    We try three things in order before creating a new incident:

    1. If there's already an active incident for this device, just add a note to it.
       This is the common case once an outage is underway — no need for a new ticket.

    2. If there's an automatic incident that was resolved very recently (within the
       reopen window), reopen it. A flapping link shouldn't generate a fresh ticket
       every time it comes back and immediately goes down again.

    3. If neither applies, open a new incident.

    The database's partial unique index (incident_one_active_automatic_per_device)
    backs up case 1 at the SQL level — if two monitoring cycles race and both reach
    case 3, the second INSERT will raise an IntegrityError instead of creating a duplicate.
    """
    active = Incident.objects.filter(device=device, status__in=ACTIVE_INCIDENT).first()
    if active:
        _timeline(active, "Monitoring: the device is not responding.", at=at)
        return active

    window = at - timedelta(minutes=settings.INCIDENT_REOPEN_WINDOW_MINUTES)
    recent = (
        Incident.objects.filter(device=device, source=IncidentSource.AUTOMATIC,
                                status=S.RESOLVED, resolved_at__gte=window)
        .order_by("-resolved_at")
        .first()
    )
    if recent:
        recent.status = S.IN_PROGRESS if recent.assigned_to_id else S.OPEN
        recent.resolved_at = None
        recent.save()
        _timeline(recent, "Reopened: the failure recurred shortly after resolution.", at=at)
        _announce(recent, None, "reopened after a repeat failure")
        return recent

    simulated = source == "simulated"
    incident = Incident.objects.create(
        device=device, site=device.site, source=IncidentSource.AUTOMATIC,
        title=f"{device.name} is not responding",
        description=(
            f"{failures} consecutive {'simulated ' if simulated else 'SNMP '}checks received "
            f"no response from {device.asset_reference} ({device.management_ip})."
        ),
        severity=device.criticality, priority=PRIORITY_FOR_SEVERITY[device.criticality],
        created_at=at,
    )
    _timeline(incident, "Raised automatically by monitoring.", at=at)
    log_activity(None, "incident.created", incident,
                 f"{incident.reference} raised by monitoring")
    notify(managers(), NotificationKind.DEVICE_ALERT,
           f"New incident {incident.reference}: {incident.title}", _link(incident))
    _alert_if_critical(incident)
    return incident


def handle_device_recovered(device, *, at) -> Incident | None:
    """Handle the automatic incident when a device comes back online.

    Two paths:
    - If nobody has picked up the incident (still Open), the system resolves it
      automatically. No point leaving an open ticket for an alert that cleared itself.
    - If a technician is assigned, we leave the incident open and add a note asking
      them to verify and close it. The technician may need to understand why it went
      down even if it's back up now.
    """
    incident = (
        Incident.objects.select_for_update(of=("self",))
        .filter(device=device, source=IncidentSource.AUTOMATIC, status__in=ACTIVE_INCIDENT)
        .first()
    )
    if incident is None:
        return None
    if incident.status == S.OPEN:
        # Nobody is working on it — the system can close the loop automatically.
        incident.status, incident.resolved_at = S.RESOLVED, at
        incident.resolution = "Recovered automatically: the device is responding again."
        incident.save()
        _timeline(incident, "Resolved automatically after recovery.", at=at)
        notify(managers(), NotificationKind.INCIDENT_STATUS,
               f"{incident.reference} resolved automatically", _link(incident))
    else:
        # Someone is on it — let them know the device is back and ask them to confirm.
        _timeline(incident, "Monitoring: the device is responding again. "
                            "Please confirm and resolve.", at=at)
        notify([incident.assigned_to], NotificationKind.INCIDENT_STATUS,
               f"{incident.reference}: device recovered, please confirm", _link(incident))
    return incident


def release_technician_incidents(user, actor) -> None:
    """Put all of a technician's active incidents back in the unassigned queue.

    Called when their account is deactivated or their role changes so incidents
    don't sit assigned to someone who can no longer log in and work them.
    """
    for incident in Incident.objects.filter(assigned_to=user, status__in=ACTIVE_INCIDENT):
        incident.assigned_to, incident.status = None, S.OPEN
        incident.save()
        _timeline(incident, f"Unassigned: {user.display_name} is no longer available.", actor)
