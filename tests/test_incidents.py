import pytest

from apps.incidents.services import assign_incident, create_incident
from tests.conftest import fail

pytestmark = pytest.mark.django_db


def post(api, user, incident, path, data=None):
    return api(user).post(f"/api/v1/incidents/{incident.pk}/{path}/", data or {}, format="json")


@pytest.fixture
def incident(tech, device):
    return create_incident(actor=tech, device=device, title="Link down", description="No link")


def test_create_incident_via_api(api, tech, device):
    r = api(tech).post("/api/v1/incidents/", {"device": device.pk, "title": "T", "description": "D",
                                              "severity": "high"}, format="json")
    assert r.status_code == 201
    body = r.json()
    assert body["reference"].startswith("INC-") and body["status"] == "open"
    assert body["site"] == device.site_id and body["priority"] == "high"


def test_create_requires_title_and_description(api, tech, device):
    r = api(tech).post("/api/v1/incidents/", {"device": device.pk}, format="json")
    assert r.status_code == 400 and {"title", "description"} <= set(r.json())


def test_supervisor_cannot_create(api, supervisor, device):
    r = api(supervisor).post("/api/v1/incidents/", {"device": device.pk, "title": "T",
                                                    "description": "D"}, format="json")
    assert r.status_code == 403


def test_technician_cannot_report_on_unassigned_device(api, tech2, device):
    r = api(tech2).post("/api/v1/incidents/", {"device": device.pk, "title": "T",
                                               "description": "D"}, format="json")
    assert r.status_code in (400, 403, 404)


def test_critical_incident_notifies_managers(admin, supervisor, tech, device):
    from apps.notifications.models import Notification
    create_incident(actor=tech, device=device, title="x", description="y", severity="critical")
    assert Notification.objects.filter(kind="incident_critical").count() == 2


def test_assign_moves_to_assigned_and_notifies(api, admin, tech, incident):
    r = post(api, admin, incident, "assign", {"technician": tech.pk})
    assert r.status_code == 200 and r.json()["status"] == "assigned"
    from apps.notifications.models import Notification
    assert Notification.objects.filter(recipient=tech, kind="incident_assigned").exists()


def test_assign_rejects_non_technician(api, admin, supervisor, incident):
    assert post(api, admin, incident, "assign", {"technician": supervisor.pk}).status_code == 400


def test_technician_cannot_assign(api, tech, incident):
    assert post(api, tech, incident, "assign", {"technician": tech.pk}).status_code == 403


def test_full_lifecycle(api, admin, supervisor, tech, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    assert post(api, tech, incident, "transition", {"action": "start"}).json()["status"] == "in_progress"
    r = post(api, tech, incident, "transition", {"action": "resolve", "resolution": "Cable swapped"})
    assert r.json()["status"] == "resolved" and r.json()["resolved_at"]
    assert post(api, supervisor, incident, "transition", {"action": "close"}).json()["status"] == "closed"
    assert incident.notes.filter(kind="system").count() >= 4


def test_invalid_transitions_conflict(api, admin, tech, incident):
    assert post(api, admin, incident, "transition", {"action": "start"}).status_code == 409
    assert post(api, admin, incident, "transition", {"action": "resolve",
                                                     "resolution": "x"}).status_code == 409
    assert post(api, admin, incident, "transition", {"action": "close"}).status_code == 409
    assert post(api, admin, incident, "transition", {"action": "teleport"}).status_code == 400


def test_resolution_text_required(api, admin, tech, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    post(api, tech, incident, "transition", {"action": "start"})
    r = post(api, tech, incident, "transition", {"action": "resolve", "resolution": "  "})
    assert r.status_code == 400 and "resolution" in r.json()


def test_only_assigned_technician_can_work_it(api, admin, tech, tech2, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    assert post(api, tech2, incident, "transition", {"action": "start"}).status_code in (403, 404)


def test_supervisor_cannot_start_or_resolve(api, admin, supervisor, tech, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    assert post(api, supervisor, incident, "transition", {"action": "start"}).status_code == 403


def test_reopen_resolved(api, admin, tech, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    post(api, tech, incident, "transition", {"action": "start"})
    post(api, tech, incident, "transition", {"action": "resolve", "resolution": "ok"})
    r = post(api, tech, incident, "transition", {"action": "reopen"})
    assert r.status_code == 200 and r.json()["status"] == "in_progress" and r.json()["resolved_at"] is None


def test_closed_incident_is_frozen(api, admin, supervisor, tech, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    post(api, tech, incident, "transition", {"action": "start"})
    post(api, tech, incident, "transition", {"action": "resolve", "resolution": "ok"})
    post(api, admin, incident, "transition", {"action": "close"})
    assert post(api, admin, incident, "notes", {"body": "late"}).status_code == 409
    assert api(admin).patch(f"/api/v1/incidents/{incident.pk}/", {"title": "x"},
                            format="json").status_code == 409
    assert post(api, admin, incident, "assign", {"technician": tech.pk}).status_code == 409


def test_notes(api, admin, tech, tech2, incident):
    assign_incident(actor=admin, incident=incident, technician=tech)
    r = post(api, tech, incident, "notes", {"body": "Checked the cable"})
    assert r.status_code == 201
    detail = api(tech).get(f"/api/v1/incidents/{incident.pk}/").json()
    assert any(n["body"] == "Checked the cable" and n["kind"] == "note" for n in detail["notes"])
    assert post(api, tech, incident, "notes", {"body": ""}).status_code == 400
    assert post(api, tech2, incident, "notes", {"body": "x"}).status_code in (403, 404)


def test_unassign_returns_to_open(api, admin, tech, incident):
    post(api, admin, incident, "assign", {"technician": tech.pk})
    r = post(api, admin, incident, "assign", {"technician": None})
    assert r.json()["status"] == "open" and r.json()["assigned_to"] is None


def test_technician_sees_only_own_or_device_scope(api, admin, tech, tech2, incident):
    assert api(tech2).get("/api/v1/incidents/").json()["count"] == 0
    assert api(tech2).get(f"/api/v1/incidents/{incident.pk}/").status_code == 404


def test_allowed_actions_follow_role(api, admin, supervisor, tech, incident):
    assign_incident(actor=admin, incident=incident, technician=tech)
    url = f"/api/v1/incidents/{incident.pk}/"
    assert "start" in api(tech).get(url).json()["allowed_actions"]
    assert "start" not in api(supervisor).get(url).json()["allowed_actions"]
    assert "assign" in api(supervisor).get(url).json()["allowed_actions"]


def test_filters(api, admin, tech, device, incident):
    client = api(admin)
    assert client.get("/api/v1/incidents/?status=open").json()["count"] == 1
    assert client.get("/api/v1/incidents/?status=closed").json()["count"] == 0
    assert client.get("/api/v1/incidents/?active=true").json()["count"] == 1
    assert client.get(f"/api/v1/incidents/?device={device.pk}").json()["count"] == 1
    assert client.get("/api/v1/incidents/?search=Link").json()["count"] == 1


def test_database_forbids_two_active_automatic_incidents(monitored):
    from django.db import IntegrityError, transaction
    from apps.incidents.models import Incident
    for m in (3, 2, 1):
        fail(monitored, m)
    with pytest.raises(IntegrityError), transaction.atomic():
        Incident.objects.create(device=monitored, site=monitored.site, source="automatic",
                                title="dup", description="dup", severity="high", priority="high")
