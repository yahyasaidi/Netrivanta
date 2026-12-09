import pytest

from apps.incidents.services import create_incident
from tests.conftest import ok

pytestmark = pytest.mark.django_db
CHARTS = ["device-status", "availability", "response-time", "incident-severity",
          "incident-status", "maintenance"]


def test_admin_summary_counts_real_data(api, admin, monitored, tech):
    ok(monitored)
    create_incident(actor=tech, device=monitored, title="t", description="d", severity="critical")
    body = api(admin).get("/api/v1/dashboard/summary/").json()
    assert body["role"] == "administrator"
    assert body["devices"]["total"] == 1 and body["devices"]["online"] == 1
    assert body["open_incidents"] == 1 and body["critical_incidents"] == 1


def test_empty_system_returns_zeros_not_errors(api, admin, supervisor, tech):
    for user in (admin, supervisor, tech):
        assert api(user).get("/api/v1/dashboard/summary/").status_code == 200


def test_each_role_gets_its_own_summary(api, admin, supervisor, tech, monitored):
    assert api(tech).get("/api/v1/dashboard/summary/").json()["role"] == "technician"
    body = api(supervisor).get("/api/v1/dashboard/summary/").json()
    assert body["role"] == "supervisor" and "technician_workload" in body
    assert "devices" not in api(tech).get("/api/v1/dashboard/summary/").json()


def test_technician_summary_only_covers_their_devices(api, tech, tech2, monitored):
    assert api(tech).get("/api/v1/dashboard/summary/").json()["assigned_devices"] == 1
    assert api(tech2).get("/api/v1/dashboard/summary/").json()["assigned_devices"] == 0


@pytest.mark.parametrize("name", CHARTS)
def test_chart_endpoints(api, admin, monitored, name):
    ok(monitored)
    body = api(admin).get(f"/api/v1/dashboard/charts/{name}/").json()
    assert len(body["labels"]) > 0 and body["datasets"]
    assert all(len(d["data"]) == len(body["labels"]) for d in body["datasets"])


def test_unknown_chart_404(api, admin):
    assert api(admin).get("/api/v1/dashboard/charts/nope/").status_code == 404


def test_device_status_chart_matches_database(api, admin, monitored):
    ok(monitored)
    body = api(admin).get("/api/v1/dashboard/charts/device-status/").json()
    assert dict(zip(body["keys"], body["datasets"][0]["data"]))["online"] == 1


def test_availability_chart_is_labelled_simulated(api, admin, monitored):
    ok(monitored)
    assert "imulated" in api(admin).get("/api/v1/dashboard/charts/availability/").json()["note"]


def test_availability_chart_has_gaps_not_zeros_without_data(api, admin, monitored):
    data = api(admin).get("/api/v1/dashboard/charts/availability/").json()["datasets"][0]["data"]
    assert all(v is None for v in data)


# ---- notifications and activity -------------------------------------------------
def test_notifications_read_flow(api, admin, tech, device):
    from apps.notifications.models import Notification
    create_incident(actor=tech, device=device, title="t", description="d", severity="critical")
    client = api(admin)
    assert client.get("/api/v1/notifications/unread-count/").json() == {"unread": 1}
    item = client.get("/api/v1/notifications/").json()["results"][0]
    assert item["read_at"] is None and item["link"].startswith("/incidents/")
    assert client.post(f"/api/v1/notifications/{item['id']}/read/").status_code == 200
    assert client.get("/api/v1/notifications/unread-count/").json() == {"unread": 0}
    assert Notification.objects.get(pk=item["id"]).read_at


def test_read_all(api, admin, tech, device):
    create_incident(actor=tech, device=device, title="t", description="d", severity="critical")
    create_incident(actor=tech, device=device, title="u", description="d", severity="critical")
    client = api(admin)
    client.post("/api/v1/notifications/read-all/")
    assert client.get("/api/v1/notifications/unread-count/").json()["unread"] == 0


def test_cannot_read_someone_elses_notification(api, admin, supervisor, tech, device):
    from apps.notifications.models import Notification
    create_incident(actor=tech, device=device, title="t", description="d", severity="critical")
    theirs = Notification.objects.filter(recipient=supervisor).first()
    assert api(admin).post(f"/api/v1/notifications/{theirs.pk}/read/").status_code == 404
    assert api(admin).get("/api/v1/notifications/").json()["count"] == 1


def test_simulated_alerts_are_prefixed(admin, monitored):
    from apps.notifications.models import Notification
    from tests.conftest import fail
    for m in (3, 2, 1):
        fail(monitored, m)
    assert Notification.objects.filter(kind="device_alert", title__startswith="[Simulated]").exists()


def test_activity_log_records_actions_for_admin_only(api, admin, tech, device):
    create_incident(actor=tech, device=device, title="t", description="d")
    body = api(admin).get("/api/v1/activity/").json()
    assert any(a["action"] == "incident.created" and a["actor_name"] for a in body["results"])
    assert api(tech).get("/api/v1/activity/").status_code == 403


def test_pages_render_for_each_role(client, admin, supervisor, tech):
    for user in (admin, supervisor, tech):
        client.force_login(user)
        for path in ("/", "/devices/", "/devices/1/", "/incidents/", "/maintenance/", "/reports/",
                     "/notifications/", "/profile/", "/monitoring/", "/sites/", "/interventions/"):
            response = client.get(path)
            assert response.status_code == 200, (user.role, path)
            assert b'id="page-body"' in response.content


def test_csp_blocks_inline_script(client, admin):
    client.force_login(admin)
    header = client.get("/").headers["Content-Security-Policy"]
    assert "script-src 'self'" in header and "unsafe-inline" not in header


def test_health_endpoint(client, db):
    assert client.get("/health/").status_code == 200
