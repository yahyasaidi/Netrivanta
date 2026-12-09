from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class Role(models.TextChoices):
    ADMINISTRATOR = "administrator", "Administrator"
    SUPERVISOR = "supervisor", "Supervisor"
    TECHNICIAN = "technician", "Network technician"


class User(AbstractUser):
    """Django's standard user model extended with a role and an optional phone number.

    Three roles, each with a different scope:
      Administrator — full access, manages accounts and all configuration.
      Supervisor    — reads everything, manages incidents, reviews work.
      Technician    — sees and works only the records tied to their assigned devices.

    The username is unique case-insensitively. This is enforced at the database
    level with a Lower() expression constraint so "Alice" and "alice" can't both
    exist — not just at the application level where it could be bypassed.
    """

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.TECHNICIAN)
    phone = models.CharField(max_length=30, blank=True)

    class Meta(AbstractUser.Meta):
        # Lowercases both sides before comparing so the uniqueness check is truly case-insensitive.
        constraints = [models.UniqueConstraint(Lower("username"), name="user_username_ci_unique")]

    @property
    def display_name(self) -> str:
        """Full name if available, username if not. Used everywhere names appear in the UI."""
        return self.get_full_name() or self.username

    # These predicates are used throughout the codebase instead of comparing role
    # strings directly. That way a typo becomes an AttributeError rather than a
    # silent wrong answer.
    @property
    def is_administrator(self) -> bool:
        return self.role == Role.ADMINISTRATOR

    @property
    def is_supervisor(self) -> bool:
        return self.role == Role.SUPERVISOR

    @property
    def is_technician(self) -> bool:
        return self.role == Role.TECHNICIAN
