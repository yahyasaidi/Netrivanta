from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.incidents.models import Incident
from apps.monitoring import services
from apps.monitoring.models import DailyMonitoringSummary, MonitoringEvent, MonitoringRecord
from apps.monitoring.providers import CheckResult, CheckTarget
from apps.monitoring.providers.simulated import SimulatedProvider
from apps.monitoring.providers.snmp import SnmpProvider, is_allowed_address
from apps.monitoring.selectors import coverage_pct, totals
from apps.monitoring.status import Counters, Thresholds, next_state
from tests.conftest import fail, ok

pytestmark = pytest.mark.django_db


# ---- pure rules -----------------------------------------------------------
T = Thresholds()


def test_single_failure_is_only_a_warning():
    state = next_state(Counters("online"), T, outcome="failure")
    assert state.status == "warning" and state.consecutive_failures == 1


def test_offline_after_threshold():
    state = Counters("online")
    for _ in range(3):
        state = next_state(state, T, outcome="failure")
    assert state.status == "offline" and state.recovering


def test_success_resets_failure_counter():
    state = next_state(Counters("warning", 2), T, outcome="success", response_time_ms=10)
    assert state.status == "online" and state.consecutive_failures == 0


def test_recovery_needs_consecutive_successes():
    offline = Counters("offline", 3, 0, True)
    first = next_state(offline, T, outcome="success", response_time_ms=10)
    assert first.status == "warning" and first.recovering
    second = next_state(first, T, outcome="success", response_time_ms=10)
    assert second.status == "online" and not second.recovering


def test_failure_during_recovery_resets_progress():
    first = next_state(Counters("offline", 3, 0, True), T, outcome="success", response_time_ms=10)
    again = next_state(first, T, outcome="failure")
    assert again.status == "offline" and again.consecutive_successes == 0


def test_slow_response_is_warning():
    assert next_state(Counters("online"), T, outcome="success", response_time_ms=500).status == "warning"


def test_packet_loss_is_warning():
    state = next_state(Counters("online"), T, outcome="success", response_time_ms=10,
                       packet_loss_pct=20)
    assert state.status == "warning"


def test_intermittent_failures_are_warning():
    state = next_state(Counters("online"), T, outcome="success", response_time_ms=10,
                       recent_failures=5)
    assert state.status == "warning"


def test_error_outcome_changes_nothing():
    current = Counters("online", 0, 4)
    assert next_state(current, T, outcome="error") == current


# ---- engine ---------------------------------------------------------------
def test_success_is_stored_and_marks_online(monitored):
    ok(monitored)
    monitored.refresh_from_db()
    assert monitored.status == "online" and monitored.last_success_at
    assert MonitoringRecord.objects.filter(device=monitored, outcome="success").count() == 1


def test_failures_go_offline_and_raise_one_incident(monitored):
    for minutes in (5, 4, 3, 2, 1):
        fail(monitored, minutes)
    monitored.refresh_from_db()
    assert monitored.status == "offline"
    incidents = Incident.objects.filter(device=monitored)
    assert incidents.count() == 1
    incident = incidents.get()
    assert incident.source == "automatic" and incident.severity == "high"
    assert MonitoringEvent.objects.filter(device=monitored, kind="offline").count() == 1


def test_no_incident_below_threshold(monitored):
    fail(monitored, 2)
    fail(monitored, 1)
    assert not Incident.objects.exists()


def test_no_incident_when_auto_incident_disabled(admin, monitored):
    services.update_config(actor=admin, device=monitored, auto_incident=False)
    for minutes in (3, 2, 1):
        fail(monitored, minutes)
    assert not Incident.objects.exists()


def test_recovery_resolves_unassigned_incident(monitored):
    for minutes in (6, 5, 4):
        fail(monitored, minutes)
    ok(monitored, 3)
    monitored.refresh_from_db()
    assert monitored.status == "warning"  # one success is not yet a recovery
    ok(monitored, 2)
    monitored.refresh_from_db()
    assert monitored.status == "online"
    incident = Incident.objects.get(device=monitored)
    assert incident.status == "resolved" and "automatically" in incident.resolution
    assert MonitoringEvent.objects.filter(device=monitored, kind="recovered").exists()


def test_recovery_does_not_resolve_assigned_incident(admin, tech, monitored):
    from apps.incidents.services import assign_incident
    for minutes in (6, 5, 4):
        fail(monitored, minutes)
    incident = Incident.objects.get(device=monitored)
    assign_incident(actor=admin, incident=incident, technician=tech)
    ok(monitored, 3)
    ok(monitored, 2)
    incident.refresh_from_db()
    assert incident.status == "assigned"
    assert incident.notes.filter(body__contains="confirm").exists()


def test_repeat_failure_after_recovery_reopens_recent_incident(monitored):
    for minutes in (20, 19, 18):
        fail(monitored, minutes)
    ok(monitored, 17)
    ok(monitored, 16)
    for minutes in (10, 9, 8):
        fail(monitored, minutes)
    assert Incident.objects.filter(device=monitored).count() == 1
    assert Incident.objects.get(device=monitored).status == "open"


def test_new_incident_after_reopen_window(monitored):
    for minutes in (200, 199, 198):
        fail(monitored, minutes)
    ok(monitored, 197)
    ok(monitored, 196)
    for minutes in (5, 4, 3):
        fail(monitored, minutes)
    assert Incident.objects.filter(device=monitored).count() == 2


def test_continued_outage_adds_no_second_incident(monitored):
    for minutes in range(10, 0, -1):
        fail(monitored, minutes)
    assert Incident.objects.filter(device=monitored).count() == 1
    assert MonitoringEvent.objects.filter(device=monitored, kind="offline").count() == 1


def test_maintenance_in_progress_suppresses_incident(admin, tech, monitored):
    from apps.maintenance.models import Maintenance
    Maintenance.objects.create(device=monitored, site=monitored.site, maintenance_type="preventive",
                               description="x", status="in_progress", scheduled_for=timezone.now(),
                               estimated_minutes=60, assigned_to=tech)
    for minutes in (3, 2, 1):
        fail(monitored, minutes)
    assert not Incident.objects.exists()
    assert MonitoringEvent.objects.filter(device=monitored, kind="suppressed").exists()


def test_error_records_do_not_change_status_or_count_as_failures(monitored):
    ok(monitored, 3)
    for minutes in (2, 1):
        services.apply_result(monitored.pk, CheckResult("snmp", "error", error="boom"),
                              at=timezone.now() - timedelta(minutes=minutes))
    monitored.refresh_from_db()
    assert monitored.status == "online"
    assert monitored.monitoring.last_error == "boom"


def test_stale_device_reports_unknown(monitored):
    ok(monitored, 1)
    config = monitored.monitoring
    config.stale_after = timezone.now() - timedelta(minutes=1)
    config.save()
    from apps.inventory.models import NetworkDevice
    from apps.inventory.selectors import with_effective_status
    assert with_effective_status(NetworkDevice.objects.all()).get().current_status == "unknown"


def test_availability_numbers(monitored):
    for minutes in (5, 4, 3):
        ok(monitored, minutes, ms=10)
    fail(monitored, 2)
    result = totals([monitored.pk], "simulated", timezone.localdate() - timedelta(days=1),
                    timezone.localdate())
    assert result.checks == 4 and result.ok == 3 and result.failed == 1
    assert result.availability == 75.0


def test_availability_api_has_no_data_value_when_empty(api, admin, monitored):
    body = api(admin).get(f"/api/v1/devices/{monitored.pk}/monitoring/availability/").json()
    assert body["current"]["availability_pct"] is None and body["current"]["checks"] == 0


def test_recurring_problem_flag(api, admin, monitored):
    for cycle in range(3):
        base = 100 - cycle * 20
        for i in range(3):
            fail(monitored, base - i)
        ok(monitored, base - 5)
        ok(monitored, base - 6)
    body = api(admin).get(f"/api/v1/devices/{monitored.pk}/monitoring/availability/").json()
    assert body["outages_last_30_days"] >= 3 and body["recurring_problem"] is True


def test_retention_rolls_up_then_deletes(monitored, settings):
    settings.MONITORING_RAW_RETENTION_DAYS = 2
    old = timezone.now() - timedelta(days=5)
    for i in range(4):
        ok(monitored, 5 * 24 * 60 - i, ms=10)
    fail(monitored, 5 * 24 * 60 - 10)
    ok(monitored, 1)
    services.apply_retention()
    assert MonitoringRecord.objects.filter(checked_at__lt=old + timedelta(days=1)).count() == 0
    summary = DailyMonitoringSummary.objects.get(device=monitored,
                                                 day=timezone.localdate(old))
    assert summary.ok_count == 4 and summary.failed_count == 1
    assert MonitoringRecord.objects.count() == 1


def test_rollup_is_idempotent(monitored):
    ok(monitored, 3 * 24 * 60)
    services.rollup_completed_days()
    services.rollup_completed_days()
    assert DailyMonitoringSummary.objects.count() == 1


def test_claim_due_checks_reserves_devices(monitored):
    now = timezone.now()
    assert len(services.claim_due_checks(now, 10)) == 1
    assert services.claim_due_checks(now, 10) == []


def test_run_cycle_checks_due_devices(monitored):
    assert services.run_cycle() == 1
    monitored.refresh_from_db()
    assert monitored.status == "online"
    assert MonitoringRecord.objects.filter(source="simulated").count() == 1


def test_disabled_device_is_not_checked(admin, monitored):
    services.update_config(actor=admin, device=monitored, enabled=False)
    assert services.run_cycle() == 0


def test_cannot_enable_monitoring_on_inactive_device(admin, device):
    from apps.core.exceptions import ConflictError
    from apps.inventory.services import deactivate_device
    deactivate_device(actor=admin, device=device)
    with pytest.raises(ConflictError):
        services.update_config(actor=admin, device=device, enabled=True)


# ---- providers --------------------------------------------------------------
def test_simulated_scenarios():
    provider = SimulatedProvider()
    down = provider.check(CheckTarget(1, "192.0.2.1", scenario="down"))
    assert down.outcome == "failure" and down.source == "simulated"
    slow = provider.check(CheckTarget(1, "192.0.2.1", scenario="slow"))
    assert slow.outcome == "success" and slow.response_time_ms >= 250
    stable = provider.check(CheckTarget(1, "192.0.2.1"))
    assert stable.response_time_ms < 50


def test_simulation_command(admin, monitored):
    call_command("simulate", "RTR-1", "down", "--checks", "3")
    monitored.refresh_from_db()
    assert monitored.status == "offline"


def test_snmp_disabled_by_default_makes_no_request(settings):
    settings.SNMP_ENABLED = False
    result = SnmpProvider().check(CheckTarget(1, "192.0.2.1", snmp_credential="X"))
    assert result.outcome == "error" and "disabled" in result.error


def test_snmp_refuses_address_outside_allowlist(settings):
    settings.SNMP_ENABLED = True
    settings.SNMP_ALLOWED_NETWORKS = ["10.0.0.0/8"]
    result = SnmpProvider().check(CheckTarget(1, "8.8.8.8", snmp_credential="X"))
    assert result.outcome == "error" and "no request was sent" in result.error


def test_snmp_without_credential_is_an_error(settings):
    settings.SNMP_ENABLED = True
    settings.SNMP_ALLOWED_NETWORKS = ["192.0.2.0/24"]
    result = SnmpProvider().check(CheckTarget(1, "192.0.2.1", snmp_credential=""))
    assert result.outcome == "error"


def test_allowlist_matching():
    assert is_allowed_address("10.1.2.3", ["10.0.0.0/8"])
    assert not is_allowed_address("11.1.2.3", ["10.0.0.0/8"])
    assert not is_allowed_address("10.1.2.3", ["garbage"])


def test_monitoring_config_api_never_returns_secrets(api, admin, monitored):
    body = api(admin).get(f"/api/v1/devices/{monitored.pk}/monitoring/config/").json()
    assert not any("community" in k or "key" in k for k in body)


def test_simulate_endpoint_admin_only_and_gated(api, admin, tech, monitored, settings):
    url = f"/api/v1/devices/{monitored.pk}/simulate/"
    body = {"scenario": "down", "run_checks": 3}
    assert api(tech).post(url, body, format="json").status_code in (403, 404)
    assert api(admin).post(url, body, format="json").status_code == 200
    settings.SIMULATION_CONTROLS_ENABLED = False
    assert api(admin).post(url, body, format="json").status_code == 404


def test_invalid_scenario_rejected(api, admin, monitored):
    r = api(admin).post(f"/api/v1/devices/{monitored.pk}/simulate/", {"scenario": "explode"},
                        format="json")
    assert r.status_code == 400


def test_config_validation(api, admin, monitored):
    url = f"/api/v1/devices/{monitored.pk}/monitoring/config/"
    assert api(admin).patch(url, {"interval_seconds": 5}, format="json").status_code == 400
    assert api(admin).patch(url, {"interval_seconds": 120}, format="json").status_code == 200
