"""
System checks, migration drift, and dependency hygiene regression tests (A1).
Ensures a fresh checkout passes Django system checks (including postgres.E005
for SearchVectorField/GinIndex), has zero ungenerated migrations, and keeps
production requirements pinned and free of test/dev tooling.
"""
import os
from pathlib import Path
import re

import django

os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "documind.settings")
django.setup()

from django.conf import settings
from django.core.checks import run_checks
from django.core.management import call_command


BACKEND_DIR = Path(__file__).resolve().parent.parent


def test_postgres_app_installed_for_search_vector_and_gin_index():
    """P0-1 regression: django.contrib.postgres must be registered in INSTALLED_APPS."""
    assert "django.contrib.postgres" in settings.INSTALLED_APPS


def test_django_system_checks_pass_without_errors():
    """Django system checks must report zero errors."""
    errors = [issue for issue in run_checks() if issue.is_serious()]
    assert errors == [], f"Unexpected Django system check errors: {errors}"


def test_no_pending_model_migrations():
    """Models and migrations must remain in sync (makemigrations --check --dry-run)."""
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)


def test_production_requirements_pinned_and_clean():
    """Production requirements.txt must pin exact versions and exclude dev/test packages."""
    req_path = BACKEND_DIR / "requirements.txt"
    lines = [
        line.strip()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert lines, "requirements.txt should not be empty"

    forbidden_dev_packages = {"pytest", "pytest-django", "reportlab"}
    pin_pattern = re.compile(r"^[A-Za-z0-9_.\-\[\]]+==[A-Za-z0-9_.\-+]+$")

    for line in lines:
        assert pin_pattern.match(line), f"Unpinned dependency in requirements.txt: {line!r}"
        pkg_name = line.split("==", 1)[0].split("[", 1)[0].lower()
        assert pkg_name not in forbidden_dev_packages, (
            f"Dev/test package {pkg_name!r} must live in requirements-dev.txt, not requirements.txt"
        )

    dev_req_path = BACKEND_DIR / "requirements-dev.txt"
    dev_text = dev_req_path.read_text(encoding="utf-8")
    assert "-r requirements.txt" in dev_text
    assert "pytest==" in dev_text
    assert "reportlab==" in dev_text
