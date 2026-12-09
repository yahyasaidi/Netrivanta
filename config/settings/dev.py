from django.core.management.utils import get_random_secret_key

from config.env import env_bool

from .base import *  # noqa: F403

DEBUG = True
# Set DJANGO_SECRET_KEY in .env, otherwise sessions are lost on every restart.
SECRET_KEY = SECRET_KEY or get_random_secret_key()  # noqa: F405
SIMULATION_CONTROLS_ENABLED = env_bool("SIMULATION_CONTROLS_ENABLED", True)
