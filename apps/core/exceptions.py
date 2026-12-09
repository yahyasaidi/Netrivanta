"""Domain exceptions raised by services, and how they map to HTTP responses.

Services raise plain Python exceptions — ConflictError, PermissionDenied,
ValidationError. This handler translates them into the right status codes so
views don't have to contain any error-handling logic themselves.

What each code means in this project:
  400  invalid input — the data the client sent doesn't pass validation
  403  not allowed — the user's role doesn't permit this action
  404  not found — the record doesn't exist or is outside this user's scope
  409  conflict — the request is valid but the current state of the data
       prevents it (e.g. archiving a site with active devices, or starting a
       maintenance task that isn't scheduled yet)
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


class ConflictError(Exception):
    """Something valid was requested, but the data's current state won't allow it.

    Examples: trying to archive a site that still has active devices, trying
    to start a maintenance task that hasn't been scheduled yet, or reopening
    an incident when a newer one is already open for the same device.
    """


def api_exception_handler(exc, context):
    # Django raises its own ValidationError in some places (e.g. password validators).
    # Wrap it as a DRF ValidationError so it serialises consistently as 400.
    if isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "error_dict") else {"detail": exc.messages}
        exc = ValidationError(detail)

    if isinstance(exc, ConflictError):
        return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)

    # An unexpected IntegrityError usually means two concurrent requests raced past
    # the service-layer checks (e.g. both tried to insert the same automatic incident).
    # Return 409 so the client knows it was a conflict, not a server bug.
    if isinstance(exc, IntegrityError):
        return Response(
            {"detail": "This change conflicts with an existing record."},
            status=status.HTTP_409_CONFLICT,
        )

    # Everything else — PermissionDenied, NotAuthenticated, 404, etc. —
    # goes through DRF's standard handler unchanged.
    return exception_handler(exc, context)
