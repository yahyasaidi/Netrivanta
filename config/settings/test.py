from .base import *  # noqa: F403

SECRET_KEY = "test-only-key-not-used-anywhere-else-0123456789abcdef"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SIMULATION_CONTROLS_ENABLED = True
SNMP_ENABLED = False
STATICFILES_DIRS = [BASE_DIR / "static"]  # noqa: F405
