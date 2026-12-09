from django.conf import settings

from .models import ActivityLog


def app_context(request):
    """Make a handful of application-wide values available in every template.

    Returns an empty dict for unauthenticated requests so the login page
    doesn't have to handle these variables.
    """
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}

    return {
        # Passed to JavaScript so it can format timestamps in the right timezone
        # instead of whatever the browser's local setting happens to be.
        "display_time_zone": settings.TIME_ZONE,
        # Controls whether the simulation-scenario buttons appear in the UI.
        # These are only useful when actively testing or demoing the platform.
        "simulation_controls": settings.SIMULATION_CONTROLS_ENABLED,
        # Shows a small "demo data" banner when seed_demo has been run,
        # so nobody confuses the generated devices with a real network.
        "has_demo_data": ActivityLog.objects.filter(action="demo.seeded").exists(),
    }
