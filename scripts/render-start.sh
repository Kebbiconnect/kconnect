#!/usr/bin/env bash
set -euo pipefail
# Works without Render's paid pre-deploy feature. A PostgreSQL advisory lock
# serializes overlapping instance startups before Gunicorn starts.
python manage.py release_migrate
# §67 emergency traffic cut (23 Dec 2026): one process with threads
# instead of three sync workers. The public-response cache is
# process-local (LocMem), so three workers meant three separate
# caches and up to three database reads for the same public page.
# One threaded process keeps one shared cache while still serving
# concurrent readers. Revert after the Neon reset by setting
# WEB_CONCURRENCY=3 (and WEB_THREADS=1) in Render, or restoring
# --workers 3 here.
exec gunicorn KPN.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_CONCURRENCY:-1}" --threads "${WEB_THREADS:-8}" --worker-class gthread --timeout 60 --access-logfile - --error-logfile -
