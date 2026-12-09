"""Minimal helpers for reading configuration from environment variables."""

import os
from pathlib import Path


def load_dotenv(path: Path) -> None:
    """Read KEY=VALUE pairs from a .env file into the process environment.

    Real environment variables always win — if POSTGRES_PASSWORD is already set
    in the environment (as it would be in production), the value in .env is ignored.
    This means the .env file is purely a local development convenience and can't
    accidentally override a production secret.

    Lines starting with # are comments. Lines without an = sign are ignored.
    Surrounding quote characters are stripped from values.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env(name: str, default: str = "") -> str:
    """Read a string from the environment. Returns default if the variable isn't set."""
    return os.environ.get(name, default)


def env_bool(name: str, default: bool = False) -> bool:
    """Read a boolean from the environment.

    Treated as True: "1", "true", "yes", "on" (all case-insensitive).
    Anything else — including an empty string — falls back to default.
    """
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    """Read a comma-separated list from the environment.

    Strips whitespace around each item and drops empty strings.
    Returns an empty list if the variable isn't set.
    """
    return [item.strip() for item in env(name, default).split(",") if item.strip()]
