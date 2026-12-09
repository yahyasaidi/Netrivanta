from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.exceptions import ConflictError
from apps.inventory.models import NetworkDevice
from apps.monitoring.models import Scenario
from apps.monitoring.services import run_checks_now, set_scenario


class Command(BaseCommand):
    help = "Set a simulation scenario on a device (development and demonstration only)."

    def add_arguments(self, parser):
        parser.add_argument("asset_reference")
        parser.add_argument("scenario", choices=Scenario.values)
        parser.add_argument("--checks", type=int, default=0, help="Checks to run immediately.")

    def handle(self, *args, **options):
        if not settings.SIMULATION_CONTROLS_ENABLED:
            raise CommandError("Simulation controls are disabled.")
        device = NetworkDevice.objects.filter(
            asset_reference__iexact=options["asset_reference"]
        ).first()
        if device is None:
            raise CommandError("No device has that asset reference.")
        try:
            set_scenario(actor=None, device=device, scenario=options["scenario"])
            if options["checks"]:
                run_checks_now(device, min(options["checks"], 20))
        except ConflictError as error:
            raise CommandError(str(error)) from error
        device.refresh_from_db()
        self.stdout.write(
            f"{device.asset_reference}: scenario={options['scenario']} status={device.status}"
        )
