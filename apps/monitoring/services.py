"""The monitoring engine: claim due devices, measure them, store the results."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.core.activity import log_activity
from apps.core.exceptions import ConflictError
from apps.inventory.models import DeviceStatus, NetworkDevice

from .models import (
    DailyMonitoringSummary,
    EventKind,
    MonitoringConfig,
    MonitoringEvent,
    MonitoringRecord,
    Outcome,
    Provider,
)
from .providers import CheckResult, CheckTarget, get_provider
from .status import INTERMITTENT_WINDOW, STALE_INTERVALS, Counters, Thresholds, next_state

logger = logging.getLogger(__name__)


def ensure_config(device: NetworkDevice) -> MonitoringConfig:
    """Get the monitoring config for a device, creating it if it doesn't exist yet.

    Every device gets exactly one config row, created lazily on first use.
    It starts with monitoring disabled, so just saving a device doesn't
    start any checks automatically.
    """
    config, _ = MonitoringConfig.objects.get_or_create(device=device)
    return config


def reset_state(config: MonitoringConfig) -> None:
    """Zero out all the engine counters on a config (doesn't save to the database).

    Call this when old counter values would be misleading — for example when
    re-enabling monitoring after it was off, or when switching providers.
    Without this, the engine might open an incident on the first check just
    because the failure count carried over from before.
    """
    config.consecutive_failures = 0
    config.consecutive_successes = 0
    config.recovering = False
    config.outage_handled = False
    config.window_reset_at = timezone.now()
    config.stale_after = None
    config.last_error = ""


@transaction.atomic
def update_config(*, actor, device: NetworkDevice, **data) -> MonitoringConfig:
    """Save new monitoring settings for a device.

    If the provider or the enabled flag changes, we reset the counters so
    stale failure counts from the old setup don't carry over and immediately
    trigger an incident on the first check.
    """
    ensure_config(device)
    # Row lock so two simultaneous PATCH requests don't clobber each other.
    config = MonitoringConfig.objects.select_for_update().get(device=device)
    was = (config.enabled, config.provider)
    for field, value in data.items():
        setattr(config, field, value)
    if config.enabled and not device.is_active:
        raise ConflictError("Reactivate the device before enabling monitoring.")
    if was != (config.enabled, config.provider):
        # Provider or enabled state changed — start fresh.
        reset_state(config)
        config.next_check_at = timezone.now()
        NetworkDevice.objects.filter(pk=device.pk).update(status=DeviceStatus.UNKNOWN)
    config.save()
    log_activity(actor, "monitoring.configured", device,
                 f"Monitoring settings changed for {device.asset_reference}")
    return config


def target_for(config: MonitoringConfig) -> CheckTarget:
    """Package up the info a provider needs to check this device."""
    return CheckTarget(
        device_id=config.device_id,
        ip=config.device.management_ip,
        scenario=config.scenario,
        snmp_credential=config.snmp_credential,
    )


@transaction.atomic
def apply_result(device_id: int, result: CheckResult, at: datetime | None = None) -> MonitoringRecord:
    """Store one check result and act on whatever it means for the device.

    This is where the engine does its real work. It runs in a transaction and
    takes a row lock on the device's config, so two results for the same device
    can't race against each other.

    What happens, in order:
      1. Store the raw record no matter what.
      2. If the check itself errored (broken config, SNMP disabled), stop here —
         an error tells us nothing about the device.
      3. Count recent failures for the intermittent-warning calculation.
      4. Run next_state (pure function) to decide what the status should be now.
      5. Act on any status transition: open an incident, resolve one, notify people.
      6. Write the new status and updated counters back to the database.
    """
    from apps.incidents.services import handle_device_down, handle_device_recovered
    from apps.maintenance.services import is_under_maintenance
    from apps.notifications.services import notify_device_alert

    at = at or timezone.now()

    # Lock the config row so a second result for this device has to wait.
    config = (
        MonitoringConfig.objects.select_for_update(of=("self",))
        .select_related("device", "device__site")
        .get(device_id=device_id)
    )
    device = config.device

    # Step 1 — always store the raw record, even for errors.
    record = MonitoringRecord.objects.create(
        device=device, checked_at=at, source=result.source, outcome=result.outcome,
        response_time_ms=result.response_time_ms, packet_loss_pct=result.packet_loss_pct,
        error=result.error[:250],
    )

    config.last_check_at = at
    config.last_error = result.error[:250] if result.outcome == Outcome.ERROR else ""

    # Step 2 — a check error means our probe broke, not the device.
    # Save what we have and exit so we don't corrupt the counters.
    if result.outcome == Outcome.ERROR:
        config.save(update_fields=["last_check_at", "last_error"])
        return record

    # Step 3 — count failures since the last recovery for the intermittent check.
    # We only look at records after window_reset_at so failures from an old
    # outage don't make a now-healthy device look flappy.
    recent = MonitoringRecord.objects.filter(device=device, source=result.source).exclude(
        outcome=Outcome.ERROR
    )
    if config.window_reset_at:
        recent = recent.filter(checked_at__gt=config.window_reset_at)
    recent_outcomes = recent.values_list("outcome", flat=True)[:INTERMITTENT_WINDOW]

    # Step 4 — run the pure status function to get the new state.
    previous = Counters(
        device.status, config.consecutive_failures, config.consecutive_successes, config.recovering
    )
    state = next_state(
        previous,
        Thresholds(config.failure_threshold, config.recovery_threshold,
                   config.latency_warning_ms, config.loss_warning_pct),
        outcome=result.outcome,
        response_time_ms=result.response_time_ms,
        packet_loss_pct=result.packet_loss_pct,
        recent_failures=sum(1 for outcome in recent_outcomes if outcome == Outcome.FAILURE),
    )

    config.consecutive_failures = state.consecutive_failures
    config.consecutive_successes = state.consecutive_successes
    config.recovering = state.recovering
    # stale_after is our dead-worker safety net: once this passes, the UI shows Unknown
    # instead of whatever status was last written, preventing a stale "Online" forever.
    config.stale_after = at + timedelta(seconds=config.interval_seconds * STALE_INTERVALS)

    # Shorthand so the transition logic below stays readable.
    def event(kind, detail, incident=None):
        MonitoringEvent.objects.create(
            device=device, kind=kind, source=result.source, detail=detail,
            incident=incident, occurred_at=at,
        )

    went_offline = state.status == DeviceStatus.OFFLINE and previous.status != DeviceStatus.OFFLINE
    recovered = previous.recovering and not state.recovering

    # Step 5 — handle status transitions.

    if state.status == DeviceStatus.OFFLINE and not config.outage_handled:
        # Device is offline. outage_handled stops us from opening a second incident
        # for the same continuous outage on every subsequent failing check.
        if is_under_maintenance(device):
            # Someone is already working on this device — expected outage, no incident.
            if went_offline:
                event(EventKind.SUPPRESSED, "Maintenance in progress; no incident raised.")
        else:
            incident = None
            if config.auto_incident:
                incident = handle_device_down(
                    device, failures=state.consecutive_failures, source=result.source, at=at
                )
            event(EventKind.OFFLINE,
                  f"{state.consecutive_failures} consecutive checks without a response.", incident)
            notify_device_alert(device, f"{device.name} is offline", result.source)
            config.outage_handled = True

    elif recovered:
        # The device has accumulated enough consecutive successes to leave the recovering state.
        incident = handle_device_recovered(device, at=at)
        event(EventKind.RECOVERED, "Device is responding again.", incident)
        if config.outage_handled:
            # Only notify about the recovery if we also notified about the outage.
            notify_device_alert(device, f"{device.name} has recovered", result.source)
        config.outage_handled = False
        # Reset the intermittent window so pre-outage failures don't count going forward.
        config.window_reset_at = at

    elif state.status == DeviceStatus.WARNING and previous.status == DeviceStatus.ONLINE:
        # Device just slipped from Online to Warning — slow response, packet loss, or flapping.
        if result.outcome == Outcome.SUCCESS:
            event(EventKind.DEGRADED, "Slow response, packet loss or intermittent failures.")

    # Step 6 — write status and counters back.
    updates = {"status": state.status}
    if result.outcome == Outcome.SUCCESS:
        updates["last_success_at"] = at
    NetworkDevice.objects.filter(pk=device.pk).update(**updates)
    config.save()
    return record


def claim_due_checks(now: datetime, limit: int) -> list[MonitoringConfig]:
    """Grab devices that are due for a check and lock them in one transaction.

    SELECT … FOR UPDATE SKIP LOCKED means two workers can run at the same time
    and each one picks up a different set of devices — no device gets checked
    twice. Pushing next_check_at forward inside the same transaction ensures
    no other worker will touch these rows until the next interval is up.
    """
    with transaction.atomic():
        due = list(
            MonitoringConfig.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related("device")
            .filter(enabled=True, device__is_active=True, next_check_at__lte=now)
            .order_by("next_check_at")[:limit]
        )
        for config in due:
            config.next_check_at = now + timedelta(seconds=config.interval_seconds)
        MonitoringConfig.objects.bulk_update(due, ["next_check_at"])
    return due


def measure(config: MonitoringConfig) -> CheckResult:
    """Run the actual check for this device via its configured provider.

    Intentionally outside any transaction — a network call can take several
    seconds, and holding a database lock for that long would block everything
    else waiting on the same rows.
    """
    return get_provider(config.provider).check(target_for(config))


def run_cycle(limit: int = 200) -> int:
    """Run one full check cycle and return how many devices were checked.

    Three steps, deliberately kept separate:
      1. Claim due devices (transaction) — lock rows and advance next_check_at.
      2. Measure in parallel (threads, no transaction) — do the network work.
      3. Apply each result (per-device transaction) — store data and update state.

    Separating the network step from the database step means a slow device
    doesn't hold a connection open while the rest of the fleet is waiting.
    """
    due = claim_due_checks(timezone.now(), limit)
    if not due:
        return 0
    with ThreadPoolExecutor(max_workers=settings.MONITORING_MAX_PARALLEL_CHECKS) as pool:
        results = list(pool.map(measure, due))
    for config, result in zip(due, results, strict=True):
        try:
            apply_result(config.device_id, result)
        except Exception:  # noqa: BLE001 — one bad device must not stop the rest
            logger.exception("Could not apply result for device %s", config.device_id)
    return len(due)


def run_checks_now(device: NetworkDevice, count: int = 1) -> None:
    """Trigger immediate checks without waiting for the next scheduled interval.

    Used by the simulation controls in the UI and the simulate management command.
    """
    config = ensure_config(device)
    if not config.enabled or not device.is_active:
        raise ConflictError("Monitoring is not enabled for this device.")
    for _ in range(count):
        # Re-read config each time so counters updated by the previous check are visible.
        config = MonitoringConfig.objects.select_related("device").get(pk=config.pk)
        apply_result(device.pk, measure(config))


@transaction.atomic
def set_scenario(*, actor, device: NetworkDevice, scenario: str) -> MonitoringConfig:
    """Switch a simulated device to a different scenario."""
    config = ensure_config(device)
    if config.provider != Provider.SIMULATED:
        raise ConflictError("Scenarios only apply to simulated devices.")
    config.scenario = scenario
    config.save(update_fields=["scenario"])
    log_activity(actor, "monitoring.simulated", device,
                 f"Simulation scenario '{scenario}' set on {device.asset_reference}")
    return config


# ---------------------------------------------------------------- data retention

def start_of_day(day) -> datetime:
    """UTC datetime for the very start of a local calendar date."""
    return timezone.make_aware(datetime.combine(day, time.min))


def retention_boundary():
    """The oldest local date that is still served from raw MonitoringRecord rows.

    Anything before this date should already have been rolled up into summary
    rows and the raw data deleted.
    """
    return timezone.localdate() - timedelta(days=settings.MONITORING_RAW_RETENTION_DAYS)


def aggregate_raw(queryset):
    """Collapse raw records into per-device, per-day, per-source totals.

    We store response sum and count separately rather than a pre-averaged value
    so that averaging across any date range later gives the correct answer —
    averaging pre-computed averages doesn't work when days have different counts.
    """
    return (
        queryset.annotate(day=TruncDate("checked_at"))
        .values("device_id", "day", "source")
        .annotate(
            ok_count=Count("id", filter=Q(outcome=Outcome.SUCCESS)),
            failed_count=Count("id", filter=Q(outcome=Outcome.FAILURE)),
            error_count=Count("id", filter=Q(outcome=Outcome.ERROR)),
            response_sum_ms=Sum("response_time_ms", filter=Q(outcome=Outcome.SUCCESS)),
            response_count=Count("response_time_ms", filter=Q(outcome=Outcome.SUCCESS)),
        )
        .order_by()
    )


def rollup_completed_days() -> int:
    """Summarise every past day that still has raw records sitting in the database.

    A day is "completed" if all its records have a checked_at before today's midnight.
    Running this more than once is safe — the upsert just overwrites the same row
    with identical numbers.
    """
    records = MonitoringRecord.objects.filter(checked_at__lt=start_of_day(timezone.localdate()))
    rows = [
        DailyMonitoringSummary(**{**row, "response_sum_ms": row["response_sum_ms"] or 0})
        for row in aggregate_raw(records)
    ]
    DailyMonitoringSummary.objects.bulk_create(
        rows,
        update_conflicts=True,
        unique_fields=["device", "day", "source"],
        update_fields=["ok_count", "failed_count", "error_count", "response_sum_ms",
                       "response_count"],
    )
    return len(rows)


@transaction.atomic
def apply_retention() -> tuple[int, int]:
    """Summarise old data, then delete what has passed its keep date.

    Always summarise before deleting. If this job runs for the first time
    on a database that already has weeks of raw records, we don't want to
    throw them away without first rolling them up.

    Returns (raw_rows_deleted, summary_rows_deleted).
    """
    rollup_completed_days()
    records, _ = MonitoringRecord.objects.filter(
        checked_at__lt=start_of_day(retention_boundary())
    ).delete()
    oldest = timezone.localdate() - timedelta(days=settings.MONITORING_SUMMARY_RETENTION_DAYS)
    summaries, _ = DailyMonitoringSummary.objects.filter(day__lt=oldest).delete()
    return records, summaries
