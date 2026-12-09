from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.core.models import TimeStampedModel


class SiteStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    ARCHIVED = "archived", "Archived"


class Site(TimeStampedModel):
    """A physical location that devices are grouped under.

    reference is a short code like "HQ" or "DAT-01" that shows up in
    references and reports. It's unique case-insensitively — "HQ" and "hq"
    are treated as the same site.

    You can't archive a site that still has active devices. That check lives
    in inventory/services.py and runs before the status change is committed.
    """

    name = models.CharField(max_length=120)
    reference = models.CharField(max_length=30)
    address = models.CharField(max_length=250, blank=True)
    description = models.TextField(blank=True)
    responsible_technician = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="responsible_sites",
    )
    status = models.CharField(max_length=10, choices=SiteStatus.choices, default=SiteStatus.ACTIVE)

    class Meta:
        ordering = ["name"]
        constraints = [
            # Case-insensitive: "HQ" and "hq" count as the same reference.
            models.UniqueConstraint(Lower("reference"), name="site_reference_ci_unique")
        ]

    def __str__(self):
        return f"{self.name} ({self.reference})"


class DeviceCategory(models.TextChoices):
    ROUTER = "router", "Router"
    SWITCH = "switch", "Switch"
    SERVER = "server", "Server"
    ACCESS_POINT = "access_point", "Access point"
    FIREWALL = "firewall", "Firewall"
    OTHER = "other", "Other equipment"


class DeviceStatus(models.TextChoices):
    ONLINE = "online", "Online"
    OFFLINE = "offline", "Offline"
    WARNING = "warning", "Warning"
    # Unknown means monitoring is off, was never enabled, or the last check is too old to trust.
    UNKNOWN = "unknown", "Unknown"


class Level(models.TextChoices):
    """Criticality scale used by both devices and incidents.

    On devices it represents how important the equipment is to the network.
    On incidents it represents how severe the problem is.
    """

    LOW = "low", "Low"
    MEDIUM = "medium", "Medium"
    HIGH = "high", "High"
    CRITICAL = "critical", "Critical"


class NetworkDevice(TimeStampedModel):
    """A single piece of network equipment.

    Things to know before touching this model:

    Devices are never deleted. When something is decommissioned, is_active is
    set to False and deactivated_at is recorded. All the incident, maintenance
    and monitoring history stays linked and readable.

    status is owned by the monitoring engine. Nothing else should write it.
    What views should use instead is effective_status, which falls back to
    Unknown when the monitoring data is too old to be trusted. This prevents
    a dead worker from leaving a stale "Online" on screen indefinitely.

    The partial unique constraint on management_ip allows the same private IP
    range to be used at different sites (10.0.0.1 can exist at both "HQ" and
    "Branch"), while still preventing two active devices from sharing an IP
    at the same site.
    """

    name = models.CharField(max_length=120)
    asset_reference = models.CharField(max_length=40)
    category = models.CharField(max_length=20, choices=DeviceCategory.choices)
    management_ip = models.GenericIPAddressField()
    manufacturer = models.CharField(max_length=80, blank=True)
    model = models.CharField(max_length=80, blank=True)
    serial_number = models.CharField(max_length=80, blank=True)
    site = models.ForeignKey(Site, on_delete=models.PROTECT, related_name="devices")
    physical_location = models.CharField(max_length=160, blank=True)
    installation_date = models.DateField(null=True, blank=True)
    description = models.TextField(blank=True)
    assigned_technician = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="assigned_devices",
    )
    criticality = models.CharField(max_length=10, choices=Level.choices, default=Level.MEDIUM)
    # Written only by the monitoring engine. Views should read effective_status instead.
    status = models.CharField(
        max_length=10, choices=DeviceStatus.choices, default=DeviceStatus.UNKNOWN, editable=False
    )
    # Recorded so the monitoring page can show "last seen X minutes ago".
    last_success_at = models.DateTimeField(null=True, blank=True, editable=False)
    is_active = models.BooleanField(default=True)
    deactivated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            # Case-insensitive: "RTR-001" and "rtr-001" are the same asset.
            models.UniqueConstraint(Lower("asset_reference"), name="device_asset_ref_ci_unique"),
            # Same private IP is fine across sites, but not within the same site.
            # Partial — inactive devices are retired, so we don't restrict them.
            models.UniqueConstraint(
                fields=["site", "management_ip"], condition=Q(is_active=True),
                name="device_active_ip_per_site_unique",
            ),
        ]
        indexes = [
            # Used by the dashboard status overview and site-scoped device queries.
            models.Index(fields=["site", "status"], name="device_site_status_idx"),
            models.Index(fields=["category"], name="device_category_idx"),
        ]

    def __str__(self):
        return f"{self.name} [{self.asset_reference}]"

    @property
    def effective_status(self) -> str:
        """The status the UI should actually display.

        Returns the stored status only when monitoring is on and the last check
        is recent enough to trust. If the worker has stopped running, stale_after
        will expire and this property returns Unknown — so a dead worker can't
        leave a device looking Online forever.

        stale_after is set by the engine to now + (interval × STALE_INTERVALS)
        after each successful check, so it expires naturally when checks stop.
        """
        config = getattr(self, "monitoring", None)
        if config is None or not config.enabled or config.stale_after is None:
            return DeviceStatus.UNKNOWN
        if config.stale_after < timezone.now():
            return DeviceStatus.UNKNOWN
        return self.status
