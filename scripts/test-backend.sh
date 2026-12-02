#!/usr/bin/env bash
set -euo pipefail
# §32 A-19: KPN_ENV accepts only development, test or production
# (KPN/settings.py raises ImproperlyConfigured for anything else).
# There is NO "staging" value — staging is abandoned; test locally
# with KPN_ENV=test. See docs/TESTING-AND-ENVIRONMENTS.md.
# NOTE: this script previously pointed at a KPN.test_settings module
# that does not exist in the tree; the suite runs against the standard
# KPN.settings with KPN_ENV=test.
export KPN_ENV=test
export SESSION_SECRET='local-test-signing-key-not-production-1234567890'
export DEBUG=False
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test core.tests staff.tests rest_api.tests --noinput
