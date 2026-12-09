from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from apps.inventory.models import NetworkDevice


class Provider(models.TextChoices):
    SIMULATED = "simulated", "Simulated"
    SNMP = "snmp", "SNMP"


class Scenario(models.TextChoices):
    """Only relevant for the simulated provider.

    Each scenario tells the simulator what kind of fake measurement to produce.
    The engine then processes that result exactly the same way it would a real one —
    statuses change, incidents open, notifications fire, everything.
    """

    STABLE = "stable", "Stable"
    DOWN = "down", "Down"
    RECOVERING = "recovering", "Recovering"
    SLOW = "slow", "Slow response"
    INTERMITTENT = "intermittent", "Intermittent"


class Outcome(models.TextChoices):
    SUCCESS = "success", "Success"
    # The device didn't respond before the timeout. Might be down, might be a fluke.
    FAILURE = "failure", "No response"
    # Something went wrong with the check itself — SNMP disabled, bad config, etc.
    # We store it so it shows up in the records list, but it never changes device status.
    ERROR = "error", "Check error"


class EventKind(models.TextChoices):
    OFFLINE = "offline", "Went offline"
    RECOVERED = "recovered", "Recovered"
    DEGRADED = "degraded", "Performance degraded"
    # The device went offline but a maintenance task was running, so we suppressed
    # the incident — the outage was expected.
    SUPPRESSED = "suppressed", "Offline during maintenance"


credential_name_validator = RegexValidator(
    r"^[A-Z][A-Z0-9_]{0,39}$", "Use capital letters, digits and underscores, e.g. CORE_RO."
)


class MonitoringConfig(models.Model):
    """Everything the engine needs to monitor one device.

    This model has two distinct sections that happen to live in the same table:

    Settings — things an administrator configures: which provider to use,
    how often to check, when to call a device offline, etc. These rarely change.

    Engine state — the counters and timestamps the worker writes after every check:
    how many failures in a row, whether we're recovering, when to check next.
    Think of these as the state machine's memory between cycles.

    They share one table because the worker always reads both together and there
    is exactly one config row per device (OneToOne).
    """

    device = models.OneToOneField(NetworkDevice, on_delete=models.CASCADE, related_name="monitoring")
    enabled = models.BooleanField(default=False)
    provider = models.CharField(max_length=10, choices=Provider.choices, default=Provider.SIMULATED)
    # Only used when provider is SIMULATED — ignored for SNMP.
    scenario = models.CharField(max_length=14, choices=Scenario.choices, default=Scenario.STABLE)
    # We only store the credential name here, never the actual secret.
    # The real SNMP community string or v3 keys live in environment variables.
    snmp_credential = models.CharField(
        max_length=40, blank=True, validators=[credential_name_validator]
    )
    # 30 seconds minimum so we don't accidentally flood a device with checks.
    interval_seconds = models.PositiveIntegerField(
        default=60, validators=[MinValueValidator(30), MaxValueValidator(86400)]
    )
    # How many checks in a row have to fail before we call the device Offline
    # and open an incident. Three by default to filter out single lost probes.
    failure_threshold = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    # How many checks in a row have to succeed before we stop saying "recovering"
    # and declare the device properly Online again.
    recovery_threshold = models.PositiveSmallIntegerField(
        default=2, validators=[MinValueValidator(1), MaxValueValidator(20)]
    )
    latency_warning_ms = models.PositiveIntegerField(default=200, validators=[MinValueValidator(1)])
    loss_warning_pct = models.PositiveSmallIntegerField(
        default=5, validators=[MaxValueValidator(100)]
    )
    # When this is on, going Offline automatically opens an incident.
    # Administrators can turn it off for devices where false alarms are acceptable.
    auto_incident = models.BooleanField(default=True)

    # ---- Engine state — the worker owns these fields, nothing else should write them ----

    # How many checks in a row have come back as failure (resets to 0 on any success).
    consecutive_failures = models.PositiveIntegerField(default=0)
    # How many checks in a row have come back as success (resets to 0 on any failure).
    consecutive_successes = models.PositiveIntegerField(default=0)

    # True while the device is climbing back from an outage. We stay in this mode
    # until consecutive_successes reaches recovery_threshold, so a single good
    # check right after an outage doesn't immediately flip the status back to Online.
    recovering = models.BooleanField(default=False)

    # Flipped to True when we've already opened or noted the incident for this outage.
    # Without this flag, every failing check after the first would try to open a new one.
    outage_handled = models.BooleanField(default=False)

    # Set to the time of the last recovery. Failure counts before this timestamp are
    # excluded from the "intermittent" calculation — otherwise an old outage would
    # make a now-stable device look flappy long after it's fine again.
    window_reset_at = models.DateTimeField(null=True, blank=True)

    # The worker pushes this forward after each check so it knows when the next one is due.
    next_check_at = models.DateTimeField(default=timezone.now)
    last_check_at = models.DateTimeField(null=True, blank=True)

    # Expiry time: set to last_check_at + (interval × STALE_INTERVALS) after each check.
    # Once this timestamp passes, effective_status shows Unknown instead of the stored value.
    # This way, if the worker dies, devices don't stay "Online" forever — they go Unknown.
    stale_after = models.DateTimeField(null=True, blank=True)

    # The last error message from an ERROR-outcome check. Cleared on the next non-error check.
    last_error = models.CharField(max_length=250, blank=True)

    class Meta:
        indexes = [
            # Only enabled configs are ever due for a check, so we index only those.
            # The worker queries this index on every cycle, so keeping it small matters.
            models.Index(fields=["next_check_at"], condition=Q(enabled=True), name="config_due_idx")
        ]


class MonitoringRecord(models.Model):
    """One check result: who we checked, when, and what happened."""

    device = models.ForeignKey(
        NetworkDevice, on_delete=models.PROTECT, related_name="monitoring_records"
    )
    checked_at = models.DateTimeField(default=timezone.now)
    source = models.CharField(max_length=10, choices=Provider.choices)
    outcome = models.CharField(max_length=10, choices=Outcome.choices)
    # These are null on failures and errors — there's no meaningful value to store.
    response_time_ms = models.FloatField(null=True, blank=True)
    packet_loss_pct = models.FloatField(null=True, blank=True)
    # Only populated when outcome is ERROR. Stores the error message so we can
    # show it on the device's monitoring page without having to read logs.
    error = models.CharField(max_length=250, blank=True)

    class Meta:
        ordering = ["-checked_at", "-id"]
        indexes = [
            # The main index for the records list page and availability queries.
            models.Index(fields=["device", "-checked_at"], name="record_device_time_idx"),
            # Used by the daily retention job to find records older than the keep window.
            models.Index(fields=["checked_at"], name="record_time_idx"),
        ]


class DailyMonitoringSummary(models.Model):
    """One rolled-up row per device per day per source.

    Raw records pile up fast — one row per check per device. After a day is
    complete we collapse it into a single summary row and delete the raw data
    (after MONITORING_RAW_RETENTION_DAYS, default 30 days). Availability queries
    then read summaries for older days and raw records for recent days, so long
    date ranges stay fast without losing precision for the last few days.

    The roll-up is an upsert, so running it multiple times on the same day
    is safe — it just overwrites the row with the same numbers.
    """

    device = models.ForeignKey(NetworkDevice, on_delete=models.PROTECT, related_name="daily_summaries")
    day = models.DateField()
    source = models.CharField(max_length=10, choices=Provider.choices)
    ok_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    error_count = models.PositiveIntegerField(default=0)
    # We store sum and count separately rather than a pre-computed average.
    # That way you can average across any date range without "averaging averages",
    # which would give the wrong answer when days have different check counts.
    response_sum_ms = models.FloatField(default=0)
    response_count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["device", "day", "source"], name="summary_unique_day")
        ]
        indexes = [models.Index(fields=["day"], name="summary_day_idx")]


class MonitoringEvent(models.Model):
    """A notable status change: went offline, came back, degraded, or was suppressed.

    Events are the feed for the device timeline page and the monitoring chart.
    When an event creates or resolves an incident, we store a foreign key to it
    so the timeline can link straight through to the incident without an extra query.
    """

    device = models.ForeignKey(
        NetworkDevice, on_delete=models.PROTECT, related_name="monitoring_events"
    )
    # Filled in when this event opened a new incident (offline) or closed one (recovered).
    incident = models.ForeignKey(
        "incidents.Incident", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="monitoring_events",
    )
    kind = models.CharField(max_length=12, choices=EventKind.choices)
    source = models.CharField(max_length=10, choices=Provider.choices)
    detail = models.CharField(max_length=250, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        indexes = [models.Index(fields=["device", "-occurred_at"], name="event_device_time_idx")]
