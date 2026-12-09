import csv
import io
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.incidents.services import create_incident
from apps.inventory.models import NetworkDevice
from apps.inventory.services import save_site
from tests.conftest import fail, ok

pytestmark = pytest.mark.django_db
TYPES = ["inventory", "monitoring", "availability", "incidents", "maintenance", "interventions", "sites"]


def get(api, user, kind, **params):
    return api(user).get(f"/api/v1/reports/{kind}/", params)


@pytest.mark.parametrize("kind", TYPES)
def test_every_report_returns_structure(api, admin, monitored, kind):
    ok(monitored)
    r = get(api, admin, kind)
    assert r.status_code == 200
    body = r.json()
    assert {"title", "columns", "rows", "total"} <= set(body)
    assert all(len(row) == len(body["columns"]) for row in body["rows"])


def test_unknown_report_is_404(api, admin):
    assert get(api, admin, "nonsense").status_code == 404


def test_reports_require_login(anonymous):
    assert anonymous.get("/api/v1/reports/inventory/").status_code in (401, 403)


def test_inventory_site_and_category_filters(api, admin, device):
    other = save_site(actor=admin, name="Other", reference="OTH")
    NetworkDevice.objects.create(name="sw", asset_reference="SW-1", category="switch", site=other,
                                 management_ip="10.2.2.2")
    assert get(api, admin, "inventory").json()["total"] == 2
    assert get(api, admin, "inventory", site=other.pk).json()["total"] == 1
    assert get(api, admin, "inventory", category="router").json()["total"] == 1


def test_incident_report_date_filter(api, admin, tech, device):
    old = create_incident(actor=tech, device=device, title="old", description="d")
    new = create_incident(actor=tech, device=device, title="new", description="d")
    type(old).objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=40))
    today = timezone.localdate()
    recent = get(api, admin, "incidents", date_from=str(today - timedelta(days=7)),
                 date_to=str(today)).json()
    assert recent["total"] == 1 and "new" in str(recent["rows"])
    everything = get(api, admin, "incidents", date_from=str(today - timedelta(days=60)),
                     date_to=str(today)).json()
    assert everything["total"] == 2


def test_incident_report_status_filter(api, admin, tech, device):
    create_incident(actor=tech, device=device, title="a", description="d")
    assert get(api, admin, "incidents", status="open").json()["total"] == 1
    assert get(api, admin, "incidents", status="closed").json()["total"] == 0


def test_invalid_date_range_rejected(api, admin):
    r = get(api, admin, "incidents", date_from="2026-02-01", date_to="2026-01-01")
    assert r.status_code == 400
    assert get(api, admin, "incidents", date_from="garbage").status_code == 400


def test_availability_report_uses_requested_source(api, admin, monitored):
    ok(monitored)
    fail(monitored)
    rows = get(api, admin, "availability", source="simulated").json()["rows"]
    assert rows and "50" in " ".join(map(str, rows[0]))
    assert get(api, admin, "availability", source="bogus").status_code == 400


def test_csv_export(api, admin, device):
    r = get(api, admin, "inventory", export="csv")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    assert "attachment" in r["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert len(rows) == 2 and "RTR-1" in rows[1]


def test_csv_neutralises_spreadsheet_formulas(api, admin, site):
    NetworkDevice.objects.create(name="=HYPERLINK(\"http://evil\")", asset_reference="X-1",
                                 category="other", site=site, management_ip="10.3.3.3")
    r = get(api, admin, "inventory", export="csv")
    cell = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))[1][0]
    assert not cell.startswith("=")


def test_technician_report_is_scoped_to_their_work(api, admin, tech, tech2, device, site):
    NetworkDevice.objects.create(name="o", asset_reference="O-1", category="other", site=site,
                                 management_ip="10.4.4.4", assigned_technician=tech2)
    assert get(api, tech, "inventory").json()["total"] == 1
    assert get(api, tech2, "inventory").json()["total"] == 1
    assert get(api, admin, "inventory").json()["total"] == 2


def test_technician_csv_is_scoped_too(api, tech, device, site):
    NetworkDevice.objects.create(name="o", asset_reference="O-1", category="other", site=site,
                                 management_ip="10.4.4.4")
    body = get(api, tech, "inventory", export="csv").content.decode("utf-8-sig")
    assert "O-1" not in body and "RTR-1" in body


def test_simulated_data_is_labelled(api, admin, monitored):
    ok(monitored)
    body = get(api, admin, "availability", source="simulated").json()
    assert "imulated" in (body.get("note") or "") + str(body["columns"]) + str(body["rows"])


def test_site_performance_report(api, supervisor, monitored):
    ok(monitored)
    body = get(api, supervisor, "sites").json()
    assert body["total"] == 1 and "MAIN" in body["rows"][0]
