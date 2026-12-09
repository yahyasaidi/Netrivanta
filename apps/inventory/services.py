from django.db import transaction
from django.utils import timezone

from apps.core.activity import log_activity
from apps.core.exceptions import ConflictError

from .models import DeviceStatus, NetworkDevice, Site, SiteStatus


@transaction.atomic
def save_site(*, actor, site: Site | None = None, **data) -> Site:
    creating = site is None
    site = site or Site()
    for field, value in data.items():
        setattr(site, field, value)
    site.save()
    verb = "created" if creating else "updated"
    log_activity(actor, f"site.{verb}", site, f"Site {site.reference} {verb}")
    return site


@transaction.atomic
def transfer_devices(*, actor, source: Site, target: Site) -> int:
    """Move every active device from one site to another.

    We check for IP address conflicts at the destination before moving anything.
    If any device would create a duplicate IP, the whole transfer is refused.
    """
    if source.pk == target.pk:
        raise ConflictError("Choose a different destination site.")
    if target.status == SiteStatus.ARCHIVED:
        raise ConflictError("Devices cannot be moved to an archived site.")
    devices = list(source.devices.select_for_update().filter(is_active=True))
    taken = set(target.devices.filter(is_active=True).values_list("management_ip", flat=True))
    clashes = [d.asset_reference for d in devices if d.management_ip in taken]
    if clashes:
        raise ConflictError(f"IP address already in use at the destination: {', '.join(clashes)}.")
    for device in devices:
        device.site = target
        device.save(update_fields=["site", "updated_at"])
        _move_pending_work(device)
        log_activity(actor, "device.transferred", device,
                     f"{device.asset_reference} moved from {source.reference} to {target.reference}")
    return len(devices)


def _move_pending_work(device: NetworkDevice) -> None:
    """Carry pending maintenance tasks along with the device when it moves.

    Tasks that haven't started yet follow the device to the new site.
    Completed tasks stay pointing at the original site — that's where the
    work actually happened.
    """
    from apps.maintenance.models import MaintenanceStatus

    device.maintenance_tasks.filter(
        status__in=[MaintenanceStatus.PLANNED, MaintenanceStatus.SCHEDULED]
    ).update(site=device.site)


@transaction.atomic
def archive_site(*, actor, site: Site) -> Site:
    count = site.devices.filter(is_active=True).count()
    if count:
        raise ConflictError(
            f"This site still has {count} active device(s). Transfer or deactivate them first."
        )
    site.status = SiteStatus.ARCHIVED
    site.save(update_fields=["status", "updated_at"])
    log_activity(actor, "site.archived", site, f"Site {site.reference} archived")
    return site


@transaction.atomic
def save_device(*, actor, device: NetworkDevice | None = None, **data) -> NetworkDevice:
    from apps.monitoring.services import ensure_config

    creating = device is None
    device = device or NetworkDevice()
    previous_site_id = device.site_id
    for field, value in data.items():
        setattr(device, field, value)
    if device.site.status == SiteStatus.ARCHIVED and device.site_id != previous_site_id:
        raise ConflictError("Devices cannot be added to an archived site.")
    if device.is_active and NetworkDevice.objects.filter(
        site=device.site, management_ip=device.management_ip, is_active=True
    ).exclude(pk=device.pk).exists():
        raise ConflictError("Another active device at this site already uses that IP address.")
    device.save()
    ensure_config(device)
    if not creating and previous_site_id != device.site_id:
        _move_pending_work(device)
    verb = "created" if creating else "updated"
    log_activity(actor, f"device.{verb}", device, f"Device {device.asset_reference} {verb}")
    return device


@transaction.atomic
def deactivate_device(*, actor, device: NetworkDevice) -> NetworkDevice:
    """Retire a device without deleting it or any of its history.

    Disables monitoring, cancels pending maintenance tasks, and stamps
    deactivated_at. The device row stays in the database with all its
    incidents, records and interventions intact.
    """
    from apps.maintenance.services import cancel_pending_for_device
    from apps.monitoring.services import ensure_config, reset_state

    if not device.is_active:
        raise ConflictError("This device is already inactive.")
    device.is_active = False
    device.deactivated_at = timezone.now()
    device.status = DeviceStatus.UNKNOWN
    device.save(update_fields=["is_active", "deactivated_at", "status", "updated_at"])
    config = ensure_config(device)
    config.enabled = False
    reset_state(config)
    config.save()
    cancel_pending_for_device(device, actor)
    log_activity(actor, "device.deactivated", device, f"Device {device.asset_reference} deactivated")
    return device


@transaction.atomic
def reactivate_device(*, actor, device: NetworkDevice) -> NetworkDevice:
    if device.is_active:
        raise ConflictError("This device is already active.")
    if device.site.status == SiteStatus.ARCHIVED:
        raise ConflictError("Move the device to an active site before reactivating it.")
    device.is_active = True
    device.deactivated_at = None
    save_device(actor=actor, device=device)
    # Monitoring stays disabled — the administrator has to re-enable it deliberately.
    log_activity(actor, "device.reactivated", device,
                 f"Device {device.asset_reference} reactivated; monitoring remains disabled")
    return device
