from datetime import timedelta

import pytest
from django.utils import timezone

from apps.maintenance.services import create_maintenance, send_upcoming_reminders

pytestmark = pytest.mark.django_db


def soon(hours=24):
    return (timezone.now() + timedelta(hours=hours)).replace(microsecond=0).isoformat()


def body(device, **over):
    return {"device": device.pk, "maintenance_type": "preventive", "description": "Check fans",
            "estimated_minutes": 60, **over}


def schedule(api, admin, device, tech, **over):
    return api(admin).post("/api/v1/maintenance/", body(
        device, assigned_to=tech.pk, scheduled_for=soon(), **over), format="json")


def test_date_and_technician_gives_scheduled(api, admin, tech, device):
    r = schedule(api, admin, device, tech)
    assert r.status_code == 201 and r.json()["status"] == "scheduled"
    assert r.json()["reference"].startswith("MNT-")


def test_without_date_is_planned(api, admin, device):
    r = api(admin).post("/api/v1/maintenance/", body(device), format="json")
    assert r.status_code == 201 and r.json()["status"] == "planned"


def test_only_admin_can_schedule(api, tech, supervisor, device):
    for user in (tech, supervisor):
        assert api(user).post("/api/v1/maintenance/", body(device), format="json").status_code == 403


def test_past_date_rejected(api, admin, tech, device):
    r = api(admin).post("/api/v1/maintenance/", body(
        device, assigned_to=tech.pk, scheduled_for=soon(-48)), format="json")
    assert r.status_code == 400 and "scheduled_for" in r.json()


def test_description_required(api, admin, device):
    r = api(admin).post("/api/v1/maintenance/", {"device": device.pk, "maintenance_type": "preventive",
                                                  "estimated_minutes": 30}, format="json")
    assert r.status_code == 400


def test_assignee_must_be_technician(api, admin, supervisor, device):
    r = api(admin).post("/api/v1/maintenance/", body(device, assigned_to=supervisor.pk), format="json")
    assert r.status_code == 400


def test_overlap_on_same_device_conflicts(api, admin, tech, tech2, device):
    assert schedule(api, admin, device, tech).status_code == 201
    r = api(admin).post("/api/v1/maintenance/", body(
        device, assigned_to=tech2.pk, scheduled_for=soon()), format="json")
    assert r.status_code == 409 and "device" in r.json()["detail"].lower()


def test_overlap_for_same_technician_conflicts(api, admin, tech, device, site):
    from apps.inventory.models import NetworkDevice
    other = NetworkDevice.objects.create(name="o", asset_reference="O-1", category="other",
                                         site=site, management_ip="10.1.1.1")
    assert schedule(api, admin, device, tech).status_code == 201
    r = schedule(api, admin, other, tech)
    assert r.status_code == 409 and "technician" in r.json()["detail"].lower()


def test_back_to_back_is_allowed(api, admin, tech, device):
    assert schedule(api, admin, device, tech).status_code == 201
    r = api(admin).post("/api/v1/maintenance/", body(
        device, assigned_to=tech.pk, scheduled_for=soon(25.5)), format="json")
    assert r.status_code == 201


def test_workflow_start_complete(api, admin, tech, device):
    task = schedule(api, admin, device, tech).json()
    url = f"/api/v1/maintenance/{task['id']}/transition/"
    assert api(tech).post(url, {"action": "start"}, format="json").json()["status"] == "in_progress"
    r = api(tech).post(url, {"action": "complete", "work_performed": "Fans cleaned"}, format="json")
    assert r.json()["status"] == "completed" and r.json()["completed_at"]
    assert r.json()["work_performed"] == "Fans cleaned"


def test_complete_requires_work_description(api, admin, tech, device):
    task = schedule(api, admin, device, tech).json()
    url = f"/api/v1/maintenance/{task['id']}/transition/"
    api(tech).post(url, {"action": "start"}, format="json")
    assert api(tech).post(url, {"action": "complete"}, format="json").status_code == 400


@pytest.mark.parametrize("sequence,expected", [
    (["complete"], 409), (["start", "start"], 409), (["start", "cancel", "start"], 409),
    (["cancel", "cancel"], 409), (["start", "complete", "start"], 409),
])
def test_invalid_transitions(api, admin, tech, device, sequence, expected):
    task = schedule(api, admin, device, tech).json()
    url = f"/api/v1/maintenance/{task['id']}/transition/"
    codes = [api(admin).post(url, {"action": a, "work_performed": "x"}, format="json").status_code
             for a in sequence]
    assert codes[-1] == expected


def test_planned_task_cannot_start(api, admin, device):
    task = api(admin).post("/api/v1/maintenance/", body(device), format="json").json()
    r = api(admin).post(f"/api/v1/maintenance/{task['id']}/transition/", {"action": "start"},
                        format="json")
    assert r.status_code == 409


def test_other_technician_cannot_start(api, admin, tech, tech2, device):
    task = schedule(api, admin, device, tech).json()
    r = api(tech2).post(f"/api/v1/maintenance/{task['id']}/transition/", {"action": "start"},
                        format="json")
    assert r.status_code in (403, 404)


def test_technician_cannot_cancel(api, admin, tech, device):
    task = schedule(api, admin, device, tech).json()
    r = api(tech).post(f"/api/v1/maintenance/{task['id']}/transition/", {"action": "cancel"},
                       format="json")
    assert r.status_code == 403


def test_cancelled_or_completed_cannot_be_edited(api, admin, tech, device):
    task = schedule(api, admin, device, tech).json()
    api(admin).post(f"/api/v1/maintenance/{task['id']}/transition/", {"action": "cancel"}, format="json")
    r = api(admin).patch(f"/api/v1/maintenance/{task['id']}/", {"description": "x"}, format="json")
    assert r.status_code == 409


def test_in_progress_limits_edits(api, admin, tech, device):
    task = schedule(api, admin, device, tech).json()
    api(tech).post(f"/api/v1/maintenance/{task['id']}/transition/", {"action": "start"}, format="json")
    url = f"/api/v1/maintenance/{task['id']}/"
    assert api(admin).patch(url, {"scheduled_for": soon(99)}, format="json").status_code == 409
    assert api(admin).patch(url, {"notes": "n"}, format="json").status_code == 200


def test_editing_schedule_rechecks_overlap(api, admin, tech, tech2, device):
    schedule(api, admin, device, tech)
    second = api(admin).post("/api/v1/maintenance/", body(
        device, assigned_to=tech2.pk, scheduled_for=soon(48)), format="json").json()
    r = api(admin).patch(f"/api/v1/maintenance/{second['id']}/", {"scheduled_for": soon()},
                         format="json")
    assert r.status_code == 409


def test_maintenance_on_inactive_device_refused(admin, device):
    from apps.core.exceptions import ConflictError
    from apps.inventory.services import deactivate_device
    deactivate_device(actor=admin, device=device)
    with pytest.raises(ConflictError):
        create_maintenance(actor=admin, device=device, maintenance_type="preventive",
                           description="x", estimated_minutes=30)


def test_overdue_view(api, admin, tech, device):
    from apps.maintenance.models import Maintenance
    task = Maintenance.objects.create(
        device=device, site=device.site, maintenance_type="preventive", description="x",
        estimated_minutes=30, status="scheduled", assigned_to=tech,
        scheduled_for=timezone.now() - timedelta(days=2))
    body_ = api(admin).get("/api/v1/maintenance/?view=overdue").json()
    assert [t["id"] for t in body_["results"]] == [task.pk] and body_["results"][0]["is_overdue"]


def test_technician_scope(api, admin, tech, tech2, device):
    schedule(api, admin, device, tech)
    assert api(tech).get("/api/v1/maintenance/").json()["count"] == 1
    assert api(tech2).get("/api/v1/maintenance/").json()["count"] == 0


def test_reminders_are_sent_once(admin, tech, device):
    from apps.notifications.models import Notification
    create_maintenance(actor=admin, device=device, assigned_to=tech, maintenance_type="preventive",
                       description="x", estimated_minutes=30,
                       scheduled_for=timezone.now() + timedelta(hours=5))
    send_upcoming_reminders()
    send_upcoming_reminders()
    assert Notification.objects.filter(kind="maintenance_upcoming").count() == 1


# ---- interventions ----------------------------------------------------------
def intervention(device, **over):
    return {"device": device.pk, "performed_at": (timezone.now() - timedelta(hours=1)).isoformat(),
            "problem": "Link flapping", "actions_performed": "Replaced cable", "outcome": "resolved",
            **over}


def test_technician_records_intervention(api, tech, device):
    r = api(tech).post("/api/v1/interventions/", intervention(device), format="json")
    assert r.status_code == 201 and r.json()["technician"] == tech.pk
    assert r.json()["reference"].startswith("INT-")


def test_intervention_cannot_be_in_future(api, tech, device):
    r = api(tech).post("/api/v1/interventions/", intervention(
        device, performed_at=(timezone.now() + timedelta(days=2)).isoformat()), format="json")
    assert r.status_code == 400


def test_intervention_required_fields(api, tech, device):
    r = api(tech).post("/api/v1/interventions/", {"device": device.pk}, format="json")
    assert r.status_code == 400 and {"problem", "actions_performed"} <= set(r.json())


def test_supervisor_cannot_record_but_can_read(api, tech, supervisor, device):
    assert api(supervisor).post("/api/v1/interventions/", intervention(device),
                                format="json").status_code == 403
    api(tech).post("/api/v1/interventions/", intervention(device), format="json")
    assert api(supervisor).get("/api/v1/interventions/").json()["count"] == 1


def test_only_author_or_admin_edits_intervention(api, admin, tech, tech2, device):
    made = api(tech).post("/api/v1/interventions/", intervention(device), format="json").json()
    url = f"/api/v1/interventions/{made['id']}/"
    assert api(tech2).patch(url, {"notes": "x"}, format="json").status_code in (403, 404)
    assert api(tech).patch(url, {"notes": "mine"}, format="json").status_code == 200
    assert api(admin).patch(url, {"notes": "admin"}, format="json").status_code == 200


def test_intervention_link_must_match_device(api, admin, tech, device, site):
    from apps.incidents.services import create_incident
    from apps.inventory.models import NetworkDevice
    other = NetworkDevice.objects.create(name="o", asset_reference="O-1", category="other",
                                         site=site, management_ip="10.1.1.1",
                                         assigned_technician=tech)
    incident = create_incident(actor=tech, device=other, title="t", description="d")
    r = api(tech).post("/api/v1/interventions/", intervention(device, incident=incident.pk),
                       format="json")
    assert r.status_code == 400


def test_interventions_filter(api, admin, tech, device):
    api(tech).post("/api/v1/interventions/", intervention(device), format="json")
    assert api(admin).get(f"/api/v1/interventions/?device={device.pk}").json()["count"] == 1
    assert api(admin).get("/api/v1/interventions/?outcome=escalated").json()["count"] == 0
