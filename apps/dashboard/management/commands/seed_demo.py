"""Fill an empty database with a demonstration network.

Everything is created through the service layer. Monitoring history is produced by
replaying the real engine with the simulated provider, so statuses, events and
automatic incidents are consistent with each other. Nothing here is measured.
"""

import random
import secrets
from datetime import timedelta

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.accounts.services import create_user
from apps.core.activity import log_activity
from apps.incidents import services as incidents
from apps.incidents.models import Incident
from apps.inventory.models import NetworkDevice, Site
from apps.inventory.services import save_device, save_site
from apps.maintenance import services as maintenance
from apps.maintenance.models import Maintenance, MaintenanceStatus
from apps.monitoring.models import MonitoringConfig
from apps.monitoring.providers.base import CheckTarget
from apps.monitoring.providers.simulated import SimulatedProvider
from apps.monitoring.services import apply_result, rollup_completed_days, update_config
from apps.notifications.models import Notification
from config.env import env

INTERVAL = 900  # seconds between replayed checks
SITES = [
    ("HQ", "Headquarters", "12 Rue de l'Exemple, Tunis"),
    ("SFX", "Sfax branch", "4 Avenue de la Démonstration, Sfax"),
    ("SOU", "Sousse branch", "8 Rue du Test, Sousse"),
    ("DC", "Data room", "Building B, Ariana"),
]
# reference, name, category, site, ip, criticality, scenario now
DEVICES = [
    ("RTR-001", "HQ edge router", "router", "HQ", "192.0.2.1", "critical", "stable"),
    ("FW-001", "HQ firewall", "firewall", "HQ", "192.0.2.2", "critical", "stable"),
    ("SW-001", "HQ core switch", "switch", "HQ", "192.0.2.3", "high", "stable"),
    ("SW-002", "HQ floor 2 switch", "switch", "HQ", "192.0.2.4", "medium", "stable"),
    ("AP-001", "HQ reception access point", "access_point", "HQ", "192.0.2.20", "low", "intermittent"),
    ("RTR-101", "Sfax router", "router", "SFX", "198.51.100.1", "high", "stable"),
    ("SW-101", "Sfax switch", "switch", "SFX", "198.51.100.2", "medium", "stable"),
    ("AP-101", "Sfax warehouse access point", "access_point", "SFX", "198.51.100.20", "medium", "down"),
    ("SRV-101", "Sfax file server", "server", "SFX", "198.51.100.10", "high", "stable"),
    ("RTR-201", "Sousse router", "router", "SOU", "203.0.113.1", "high", "slow"),
    ("SW-201", "Sousse switch", "switch", "SOU", "203.0.113.2", "medium", "stable"),
    ("AP-201", "Sousse meeting room access point", "access_point", "SOU", "203.0.113.20", "low", "stable"),
    ("SRV-001", "Authentication server", "server", "DC", "192.0.2.110", "critical", "stable"),
    ("SRV-002", "Backup server", "server", "DC", "192.0.2.111", "high", "down"),
    ("FW-002", "Data room firewall", "firewall", "DC", "192.0.2.102", "high", "stable"),
    ("UPS-001", "Data room UPS card", "other", "DC", "192.0.2.150", "medium", None),
]
# reference -> (hours ago the past outage started, duration in hours)
PAST_OUTAGES = {
    "RTR-101": [(130, 2), (52, 1.5)],
    "SW-002": [(100, 1)],
    "AP-201": [(150, 3), (96, 2), (30, 1)],
    "SRV-101": [(75, 2.5)],
}
CURRENT_OUTAGES = {"AP-101": 3, "SRV-002": 26}  # hours ago the ongoing outage began


class Command(BaseCommand):
    help = "Create demonstration accounts, equipment and simulated history."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="Password for every demo account.")
        parser.add_argument("--days", type=int, default=7, help="Days of simulated history.")

    def handle(self, *args, **options):
        if Site.objects.exists() or User.objects.exists():
            raise CommandError("The database already has data. seed_demo only fills an empty one.")
        password = options["password"] or env("SEED_DEMO_PASSWORD") or secrets.token_urlsafe(12)
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        if not 1 <= options["days"] <= 30:
            raise CommandError("--days must be between 1 and 30.")

        with transaction.atomic():
            people = self._users(password)
            devices = self._equipment(people)
            self._history(devices, options["days"])
            self._work(people, devices)
            log_activity(people["admin"], "demo.seeded", description="Demonstration data created")

        self.stdout.write(self.style.SUCCESS("Demonstration data created."))
        self.stdout.write("Accounts: " + ", ".join(u.username for u in people.values()))
        self.stdout.write(f"Password for all of them: {password}")
        self.stdout.write("Run `python manage.py run_monitor` to keep statuses current.")

    def _users(self, password):
        admin = create_user(actor=None, password=password, username="admin", first_name="Amira",
                            last_name="Ben Salah", email="admin@example.com",
                            role=Role.ADMINISTRATOR)
        people = {"admin": admin}
        for username, first, last, role in [
            ("supervisor", "Karim", "Trabelsi", Role.SUPERVISOR),
            ("tech.sami", "Sami", "Gharbi", Role.TECHNICIAN),
            ("tech.ines", "Ines", "Mansour", Role.TECHNICIAN),
        ]:
            people[username] = create_user(
                actor=admin, password=password, username=username, first_name=first,
                last_name=last, email=f"{username}@example.com", role=role)
        return people

    def _equipment(self, people):
        admin, sami, ines = people["admin"], people["tech.sami"], people["tech.ines"]
        owners = {"HQ": sami, "DC": sami, "SFX": ines, "SOU": ines}
        sites = {
            reference: save_site(actor=admin, reference=reference, name=name, address=address,
                                 responsible_technician=owners[reference])
            for reference, name, address in SITES
        }
        installed = timezone.localdate() - timedelta(days=400)
        devices = {}
        for reference, name, category, site, ip, criticality, scenario in DEVICES:
            device = save_device(
                actor=admin, asset_reference=reference, name=name, category=category,
                site=sites[site], management_ip=ip, criticality=criticality,
                manufacturer="Demo Networks", model=f"DN-{category[:2].upper()}100",
                serial_number=f"DEMO{len(devices) + 1:05d}", installation_date=installed,
                physical_location="Technical cabinet", assigned_technician=owners[site])
            if scenario:
                update_config(actor=admin, device=device, enabled=True, interval_seconds=INTERVAL)
            devices[reference] = device
        return devices

    def _history(self, devices, days):
        provider = SimulatedProvider(random.Random(2024))
        now = timezone.now()
        steps = days * 24 * 3600 // INTERVAL
        monitored = {row[0]: row[6] for row in DEVICES if row[6]}
        # Counters were reset "now" when monitoring was enabled; history precedes that.
        MonitoringConfig.objects.update(window_reset_at=None)
        for step in range(steps, -1, -1):
            at = now - timedelta(seconds=step * INTERVAL)
            hours_ago = step * INTERVAL / 3600
            for reference, final in monitored.items():
                scenario = "stable"
                if any(end_start - length < hours_ago <= end_start
                       for end_start, length in PAST_OUTAGES.get(reference, [])):
                    scenario = "down"
                if final == "down" and hours_ago <= CURRENT_OUTAGES[reference]:
                    scenario = "down"
                elif final in ("slow", "intermittent") and hours_ago <= 20:
                    scenario = final
                device = devices[reference]
                target = CheckTarget(device.pk, device.management_ip, scenario=scenario)
                apply_result(device.pk, provider.check(target), at=at)
        for reference, final in monitored.items():
            MonitoringConfig.objects.filter(device=devices[reference]).update(
                scenario=final, next_check_at=now + timedelta(seconds=INTERVAL))
        rollup_completed_days()
        # Replayed alerts would all be stamped "now", which would be misleading.
        Notification.objects.all().delete()

    def _work(self, people, devices):
        admin, sami, ines = people["admin"], people["tech.sami"], people["tech.ines"]
        now = timezone.now()

        backup = Incident.objects.filter(device=devices["SRV-002"],
                                         status="open").first()
        if backup:
            incidents.assign_incident(actor=admin, incident=backup, technician=sami)
            incidents.transition_incident(actor=sami, incident=backup, action="start")
            incidents.add_note(actor=sami, incident=backup,
                               body="No link light on the server port. Checking the power supply.")

        manual = incidents.create_incident(
            actor=sami, device=devices["SW-002"], severity="medium",
            title="Port 14 flapping on floor 2",
            description="Users in the finance office report short disconnections.")
        incidents.assign_incident(actor=admin, incident=manual, technician=sami)
        incidents.transition_incident(actor=sami, incident=manual, action="start")
        maintenance.save_intervention(
            actor=sami, device=devices["SW-002"], incident=manual,
            performed_at=now - timedelta(hours=4), problem="Port 14 flapping",
            diagnostics="Interface counters show CRC errors.",
            actions_performed="Replaced the patch cable and cleared the counters.",
            outcome="resolved")
        incidents.transition_incident(actor=sami, incident=manual, action="resolve",
                                      resolution="Faulty patch cable replaced.")

        incidents.create_incident(
            actor=ines, device=devices["RTR-201"], severity="high",
            title="Slow access from the Sousse branch",
            description="File transfers to headquarters are much slower than usual.")

        def plan(reference, technician, days_ahead, description, kind="preventive", minutes=60):
            return maintenance.create_maintenance(
                actor=admin, device=devices[reference], assigned_to=technician,
                maintenance_type=kind, description=description, estimated_minutes=minutes,
                scheduled_for=(now + timedelta(days=days_ahead)).replace(second=0, microsecond=0))

        def backdate(task, days_ago, **changes):
            start = (now - timedelta(days=days_ago)).replace(second=0, microsecond=0)
            Maintenance.objects.filter(pk=task.pk).update(
                scheduled_for=start, created_at=start - timedelta(days=3),
                scheduled_end=start + timedelta(minutes=task.estimated_minutes), **changes)

        for reference, technician, days_ago, text in [
            ("FW-001", sami, 18, "Firmware update and configuration backup"),
            ("RTR-101", ines, 11, "Replace cooling fan"),
            ("SRV-001", sami, 4, "Disk health check and patching"),
        ]:
            task = plan(reference, technician, 30, text)
            backdate(task, days_ago, status=MaintenanceStatus.COMPLETED,
                     started_at=now - timedelta(days=days_ago),
                     completed_at=now - timedelta(days=days_ago, hours=-1),
                     work_performed=f"{text}: done, device checked afterwards.")
        backdate(plan("SW-101", ines, 40, "Quarterly cabinet inspection"), 2)
        plan("RTR-001", sami, 0.5, "Configuration backup")
        plan("SW-201", ines, 3, "Firmware update", minutes=90)
        plan("FW-002", sami, 6, "Review firewall rule set", minutes=120)
        maintenance.create_maintenance(
            actor=admin, device=devices["UPS-001"], maintenance_type="corrective",
            description="Battery replacement, date to be agreed", estimated_minutes=45)
        maintenance.send_upcoming_reminders()
