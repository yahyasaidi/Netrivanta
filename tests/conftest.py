from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.inventory.services import save_device, save_site
from apps.monitoring.providers import CheckResult
from apps.monitoring.services import apply_result, update_config

PASSWORD = "a-long-test-password-1"


def make_user(username, role, **extra):
    user = User(username=username, role=role, email=f"{username}@example.com", **extra)
    user.set_password(PASSWORD)
    user.save()
    return user


@pytest.fixture
def admin(db):
    return make_user("admin", Role.ADMINISTRATOR)


@pytest.fixture
def supervisor(db):
    return make_user("super", Role.SUPERVISOR)


@pytest.fixture
def tech(db):
    return make_user("tech1", Role.TECHNICIAN)


@pytest.fixture
def tech2(db):
    return make_user("tech2", Role.TECHNICIAN)


@pytest.fixture
def site(admin):
    return save_site(actor=admin, name="Main", reference="MAIN")


@pytest.fixture
def device(admin, site, tech):
    return save_device(
        actor=admin, name="Core router", asset_reference="RTR-1", category="router",
        site=site, management_ip="192.0.2.1", criticality="high", assigned_technician=tech,
    )


@pytest.fixture
def monitored(admin, device):
    update_config(actor=admin, device=device, enabled=True, interval_seconds=60)
    return device


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def api():
    return client_for


@pytest.fixture
def anonymous():
    return APIClient()


def ok(device, minutes_ago=0, ms=20.0, loss=0.0):
    return apply_result(
        device.pk, CheckResult("simulated", "success", response_time_ms=ms, packet_loss_pct=loss),
        at=timezone.now() - timedelta(minutes=minutes_ago))


def fail(device, minutes_ago=0):
    return apply_result(
        device.pk, CheckResult("simulated", "failure", packet_loss_pct=100.0, error="no response"),
        at=timezone.now() - timedelta(minutes=minutes_ago))
