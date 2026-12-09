import pytest

from apps.inventory.models import NetworkDevice

pytestmark = pytest.mark.django_db

PAYLOAD = {"name": "Switch A", "asset_reference": "SW-9", "category": "switch",
           "management_ip": "192.0.2.50", "criticality": "medium"}


def create(api, user, site, **over):
    return api(user).post("/api/v1/devices/", {**PAYLOAD, "site": site.pk, **over}, format="json")


def test_admin_creates_device_with_monitoring_off(api, admin, site):
    response = create(api, admin, site)
    assert response.status_code == 201
    body = response.json()
    assert body["monitoring_enabled"] is False and body["status"] == "unknown"


@pytest.mark.parametrize("ip", ["999.1.1.1", "not-an-ip", "192.0.2", ""])
def test_invalid_ip_rejected(api, admin, site, ip):
    response = create(api, admin, site, management_ip=ip)
    assert response.status_code == 400 and "management_ip" in response.json()


def test_duplicate_asset_reference_rejected(api, admin, site, device):
    response = create(api, admin, site, asset_reference="RTR-1", management_ip="192.0.2.77")
    assert response.status_code == 400 and "asset_reference" in response.json()


def test_duplicate_ip_in_same_site_rejected(api, admin, site, device):
    response = create(api, admin, site, management_ip="192.0.2.1")
    assert response.status_code == 409


def test_same_ip_allowed_in_other_site(api, admin, device):
    from apps.inventory.services import save_site
    other = save_site(actor=admin, name="Other", reference="OTH")
    assert create(api, admin, other, management_ip="192.0.2.1").status_code == 201


def test_update_device(api, admin, device):
    response = api(admin).patch(f"/api/v1/devices/{device.pk}/", {"name": "Renamed"}, format="json")
    assert response.status_code == 200
    device.refresh_from_db()
    assert device.name == "Renamed"


def test_non_admin_cannot_write(api, tech, supervisor, site, device):
    for user in (tech, supervisor):
        assert create(api, user, site).status_code == 403
        assert api(user).patch(f"/api/v1/devices/{device.pk}/", {"name": "x"},
                               format="json").status_code in (403, 404)


def test_devices_cannot_be_deleted(api, admin, device):
    assert api(admin).delete(f"/api/v1/devices/{device.pk}/").status_code == 405


def test_filters_and_search(api, admin, site, device):
    create(api, admin, site)
    client = api(admin)
    assert client.get("/api/v1/devices/?category=switch").json()["count"] == 1
    assert client.get("/api/v1/devices/?search=RTR-1").json()["count"] == 1
    assert client.get("/api/v1/devices/?search=192.0.2.50").json()["count"] == 1
    assert client.get("/api/v1/devices/?criticality=high").json()["count"] == 1
    assert client.get(f"/api/v1/devices/?site={site.pk}").json()["count"] == 2


def test_pagination(api, admin, site):
    for i in range(30):
        NetworkDevice.objects.create(name=f"d{i}", asset_reference=f"A-{i}", category="other",
                                     site=site, management_ip=f"10.0.0.{i + 1}")
    first = api(admin).get("/api/v1/devices/").json()
    assert first["count"] == 30 and len(first["results"]) == 25 and first["next"]
    second = api(admin).get("/api/v1/devices/?page=2").json()
    assert len(second["results"]) == 5
    assert api(admin).get("/api/v1/devices/?page_size=1000").json()["results"].__len__() == 30


def test_technician_sees_only_assigned_devices(api, admin, tech, tech2, site, device):
    other = NetworkDevice.objects.create(name="o", asset_reference="O-1", category="other",
                                         site=site, management_ip="10.9.9.9",
                                         assigned_technician=tech2)
    mine = api(tech).get("/api/v1/devices/").json()
    assert [d["id"] for d in mine["results"]] == [device.pk]
    assert api(tech).get(f"/api/v1/devices/{other.pk}/").status_code == 404


def test_supervisor_sees_everything(api, supervisor, device):
    assert api(supervisor).get("/api/v1/devices/").json()["count"] == 1


def test_deactivate_keeps_history_and_cancels_maintenance(api, admin, monitored, tech):
    from apps.maintenance.services import create_maintenance
    from django.utils import timezone
    from datetime import timedelta
    task = create_maintenance(actor=admin, device=monitored, maintenance_type="preventive",
                              description="x", estimated_minutes=30, assigned_to=tech,
                              scheduled_for=timezone.now() + timedelta(days=1))
    assert api(admin).post(f"/api/v1/devices/{monitored.pk}/deactivate/").status_code == 200
    monitored.refresh_from_db(); task.refresh_from_db()
    assert not monitored.is_active and task.status == "cancelled"
    assert monitored.monitoring.enabled is False
    assert api(admin).post(f"/api/v1/devices/{monitored.pk}/reactivate/").status_code == 200
    monitored.refresh_from_db()
    assert monitored.is_active and monitored.monitoring.enabled is False


def test_archive_site_blocked_while_it_has_devices(api, admin, site, device):
    assert api(admin).post(f"/api/v1/sites/{site.pk}/archive/").status_code == 409


def test_transfer_devices_then_archive(api, admin, site, device):
    from apps.inventory.services import save_site
    target = save_site(actor=admin, name="Target", reference="TGT")
    r = api(admin).post(f"/api/v1/sites/{site.pk}/transfer-devices/", {"target_site": target.pk},
                        format="json")
    assert r.status_code == 200 and r.json()["moved"] == 1
    assert api(admin).post(f"/api/v1/sites/{site.pk}/archive/").status_code == 204


def test_duplicate_site_reference_rejected(api, admin, site):
    r = api(admin).post("/api/v1/sites/", {"name": "Dup", "reference": "MAIN"}, format="json")
    assert r.status_code == 400
