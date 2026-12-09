# Contributing

Thanks for taking the time to look at the code. This is a portfolio project, so the bar for
contributions is straightforward: keep the code correct, keep the tests green, and follow the
conventions already in the codebase.

## Setting up a local development environment

Requirements: Python 3.12+, PostgreSQL 14+.

```bash
git clone https://github.com/<your-username>/netrivanta.git
cd netrivanta

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements-dev.txt

cp .env.example .env
# Edit .env — set DJANGO_SECRET_KEY and POSTGRES_PASSWORD at minimum.
# Generate a key:
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Create the database role and database (adjust the password to match `.env`):

```bash
sudo -u postgres psql -c "CREATE ROLE netrivanta LOGIN PASSWORD 'change-me' CREATEDB;"
sudo -u postgres psql -c "CREATE DATABASE netrivanta OWNER netrivanta;"
```

`CREATEDB` is only needed so the test suite can create its own database.

Apply migrations and load demo data:

```bash
python manage.py migrate
python manage.py seed_demo        # optional — prints generated credentials
```

Run the two processes in separate terminals:

```bash
python manage.py runserver        # terminal 1 — http://127.0.0.1:8000
python manage.py run_monitor      # terminal 2 — monitoring worker
```

## Running the tests

```bash
python -m pytest
```

The suite requires a live PostgreSQL connection (see `pytest.ini`). It reuses the test database
across runs; pass `--create-db` to rebuild it from scratch.

## Code conventions

- One app per domain. Inside each app: `models.py`, `services.py`, `selectors.py`, `api/`.
- Business rules belong in `services.py`, not in views, signals, or model methods.
- Role-scoped reads belong in `selectors.py`. Views call selectors, not raw querysets.
- Views should stay thin: validate input with a serializer, call a service or selector, return a response.
- Pure logic (like `apps/monitoring/status.py`) should have no side effects so it stays fast to test.
- Follow the existing import order: standard library → Django → third-party → local.
- Match the surrounding style (line length ~100, f-strings, type hints in function signatures).

## Submitting changes

1. Open an issue first if the change is non-trivial — it avoids wasted work if the direction
   isn't right.
2. Branch from `main`. Keep branches focused on one concern.
3. Make sure `python -m pytest` passes before opening a pull request.
4. Write a clear PR description: what the change does and why.

## What is not in scope

- Django admin — it bypasses the service layer and is intentionally absent.
- Celery / Redis — the worker design uses PostgreSQL row locks. That tradeoff is deliberate.
- A JavaScript framework — the front-end is plain JS; there is no build step.
- Features not listed in the README's "Future improvements" section — open an issue to discuss first.
