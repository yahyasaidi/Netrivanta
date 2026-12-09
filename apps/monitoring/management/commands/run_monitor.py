import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.maintenance.services import send_upcoming_reminders
from apps.monitoring.services import apply_retention, run_cycle

HOUSEKEEPING_EVERY_SECONDS = 3600


class Command(BaseCommand):
    help = "Run the monitoring worker."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Run one cycle and exit.")
        parser.add_argument("--tick", type=float, default=5.0,
                            help="Seconds between looks for due devices.")

    def handle(self, *args, **options):
        self.running = True
        signal.signal(signal.SIGTERM, self._stop)
        signal.signal(signal.SIGINT, self._stop)
        next_housekeeping = 0.0
        self.stdout.write("Monitoring worker started.")
        while self.running:
            close_old_connections()
            try:
                if time.monotonic() >= next_housekeeping:
                    apply_retention()
                    send_upcoming_reminders()
                    next_housekeeping = time.monotonic() + HOUSEKEEPING_EVERY_SECONDS
                checked = run_cycle()
                if checked:
                    self.stdout.write(f"Checked {checked} device(s).")
            except Exception as error:  # noqa: BLE001 - keep running after a database blip
                if options["once"]:
                    raise
                self.stderr.write(f"Cycle failed: {error}")
            if options["once"]:
                break
            time.sleep(options["tick"])
        self.stdout.write("Monitoring worker stopped.")

    def _stop(self, *args):
        self.running = False
