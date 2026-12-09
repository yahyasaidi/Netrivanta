import pytest
from django.urls import reverse

from tests.conftest import PASSWORD, make_user

pytestmark = pytest.mark.django_db


def test_valid_login_redirects_to_dashboard(client, admin):
    response = client.post(reverse("login"), {"username": "admin", "password": PASSWORD})
    assert response.status_code == 302
    assert client.get("/").status_code == 200


def test_invalid_login_is_refused(client, admin):
    response = client.post(reverse("login"), {"username": "admin", "password": "wrong"})
    assert response.status_code == 200
    assert b"incorrect" in response.content
    assert client.get("/").status_code == 302


def test_inactive_user_cannot_log_in(client, admin):
    admin.is_active = False
    admin.save()
    client.post(reverse("login"), {"username": "admin", "password": PASSWORD})
    assert client.get("/").status_code == 302


def test_lockout_after_repeated_failures(client, admin):
    for _ in range(6):
        client.post(reverse("login"), {"username": "admin", "password": "wrong"})
    response = client.post(reverse("login"), {"username": "admin", "password": PASSWORD})
    assert response.status_code == 429
    assert b"Too many failed attempts" in response.content


@pytest.mark.parametrize("path", ["/", "/devices/", "/incidents/", "/reports/", "/profile/"])
def test_pages_require_login(client, path):
    response = client.get(path)
    assert response.status_code == 302 and "/login/" in response["Location"]


@pytest.mark.parametrize("path", ["devices/", "incidents/", "users/", "reports/inventory/",
                                  "notifications/", "dashboard/summary/"])
def test_api_requires_login(anonymous, path):
    assert anonymous.get(f"/api/v1/{path}").status_code in (401, 403)


@pytest.mark.parametrize("path", ["/users/", "/activity/"])
def test_admin_pages_forbidden_for_other_roles(client, tech, path):
    client.force_login(tech)
    assert client.get(path).status_code == 403


def test_admin_pages_open_for_admin(client, admin):
    client.force_login(admin)
    assert client.get("/users/").status_code == 200


@pytest.mark.parametrize("path", ["users/", "activity/"])
def test_admin_api_forbidden_for_other_roles(api, supervisor, tech, path):
    assert api(supervisor).get(f"/api/v1/{path}").status_code == 403
    assert api(tech).get(f"/api/v1/{path}").status_code == 403


def test_user_api_never_exposes_password(api, admin):
    body = api(admin).get("/api/v1/users/").json()["results"][0]
    assert "password" not in body
    me = api(admin).get("/api/v1/me/").json()
    assert "password" not in me


def test_admin_creates_user_and_password_is_hashed(api, admin):
    response = api(admin).post("/api/v1/users/", {
        "username": "new.tech", "role": "technician", "password": PASSWORD}, format="json")
    assert response.status_code == 201
    from apps.accounts.models import User
    assert User.objects.get(username="new.tech").password.startswith(("pbkdf2", "md5"))
    assert "password" not in response.json()


def test_weak_password_rejected(api, admin):
    response = api(admin).post("/api/v1/users/", {
        "username": "x", "role": "technician", "password": "short"}, format="json")
    assert response.status_code == 400


def test_admin_cannot_deactivate_self(api, admin):
    assert api(admin).post(f"/api/v1/users/{admin.pk}/deactivate/").status_code == 409


def test_deactivating_technician_releases_their_work(api, admin, tech, device):
    from apps.incidents.services import assign_incident, create_incident
    incident = create_incident(actor=tech, device=device, title="t", description="d")
    assign_incident(actor=admin, incident=incident, technician=tech)
    assert api(admin).post(f"/api/v1/users/{tech.pk}/deactivate/").status_code == 200
    incident.refresh_from_db()
    assert incident.assigned_to is None and incident.status == "open"


def test_change_own_password(api, tech):
    response = api(tech).post("/api/v1/me/password/", {
        "current_password": PASSWORD, "new_password": "another-long-password-2"}, format="json")
    assert response.status_code == 204
    tech.refresh_from_db()
    assert tech.check_password("another-long-password-2")


def test_change_password_needs_current(api, tech):
    response = api(tech).post("/api/v1/me/password/", {
        "current_password": "nope", "new_password": "another-long-password-2"}, format="json")
    assert response.status_code == 400


def test_user_cannot_change_own_role_via_profile(api, tech):
    api(tech).patch("/api/v1/me/", {"role": "administrator", "phone": "123"}, format="json")
    tech.refresh_from_db()
    assert tech.role == "technician"


def test_password_reset_sends_email(client, admin, mailoutbox):
    client.post(reverse("password_reset"), {"email": "admin@example.com"})
    assert len(mailoutbox) == 1 and "/reset/" in mailoutbox[0].body


def test_password_reset_unknown_email_gives_same_response(client, db):
    response = client.post(reverse("password_reset"), {"email": "nobody@example.com"})
    assert response.status_code == 302
