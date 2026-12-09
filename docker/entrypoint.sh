#!/bin/sh
set -e
# Only the web container prepares the database; the monitor waits for it.
if [ "$1" = "gunicorn" ]; then
  python manage.py migrate --noinput
  python manage.py collectstatic --noinput
fi
exec "$@"
