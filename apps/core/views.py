from django.db import connection
from django.http import JsonResponse


def health(request):
    """Simple liveness probe for Docker Compose and load balancers.

    We run a trivial query so the check verifies that the database connection
    works, not just that the Python process is alive. If the query fails for
    any reason, we return 503 so the orchestrator can restart the container or
    take it out of rotation.

    The response body is deliberately minimal — no version numbers, no internal
    details, nothing an attacker could learn from it.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:  # noqa: BLE001 — any database error means unhealthy
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})
