#!/bin/sh
set -eu
python manage.py migrate --noinput
if [ "${OYNA_QA_FIXTURES:-0}" = "1" ]; then
  python manage.py seed_demo
  python manage.py seed_schedules
else
  python manage.py retire_sample_venues
  python manage.py seed_almaty
  python manage.py seed_managers
  python manage.py seed_demo_reviews
fi
exec gunicorn config.wsgi --bind 0.0.0.0:8000 --workers 2
