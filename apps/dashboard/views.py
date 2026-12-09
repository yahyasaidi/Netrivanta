"""Pages are thin shells: their data comes from the API, which enforces permissions."""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render


@login_required
def page(request, title, script, nav, roles=None, pk=None):
    if roles and request.user.role not in roles:
        raise PermissionDenied
    return render(request, "page.html", {
        "title": title, "page_script": f"js/pages/{script}.js", "nav": nav, "object_id": pk,
    })
