"""
Regression tests for `manage.py seed_demo_user` management command (A5).
Verifies idempotent auditor creation, DEBUG=False safety refusal, --force override,
and end-to-end JWT login + Compliance Auditor API access.
"""
import os

import django
import pytest

os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "documind.settings")
django.setup()

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient


User = get_user_model()


@pytest.fixture(scope="session", autouse=True)
def migrate_db():
    call_command("migrate", verbosity=0)


@pytest.fixture(autouse=True)
def cleanup_seeded_user():
    yield
    User.objects.filter(username__startswith="seed_test_").delete()


def test_seed_demo_user_idempotent_and_grants_api_access():
    """Command creates auditor idempotently, allowing JWT login and /api/documents/ access."""
    username = "seed_test_auditor"
    password = "DemoSeedPassword2026!"

    with override_settings(DEBUG=True):
        call_command("seed_demo_user", username=username, password=password, email="seed@documind.local")
        # Running a second time must be idempotent without errors
        call_command("seed_demo_user", username=username, password=password, email="seed@documind.local")

    user = User.objects.get(username=username)
    assert user.is_active is True
    assert user.has_perm("documents.can_audit_documents")

    client = APIClient()
    login_resp = client.post(
        "/api/auth/login/",
        {"username": username, "password": password},
        format="json",
    )
    assert login_resp.status_code == status.HTTP_200_OK
    access_token = login_resp.data["access"]

    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
    docs_resp = client.get("/api/documents/")
    assert docs_resp.status_code == status.HTTP_200_OK


def test_seed_demo_user_refused_when_debug_false_without_force():
    """Safety guard: refuses seeding known demo credentials when DEBUG=False unless --force is set."""
    with override_settings(DEBUG=False):
        with pytest.raises(CommandError, match="Refusing to seed a demo user when DEBUG=False"):
            call_command("seed_demo_user", username="seed_test_prod", password="DemoSeedPassword2026!")


def test_seed_demo_user_allows_force_when_debug_false():
    """Explicit --force overrides the DEBUG=False guard."""
    username = "seed_test_forced"
    with override_settings(DEBUG=False):
        call_command(
            "seed_demo_user",
            username=username,
            password="DemoSeedPassword2026!",
            force=True,
        )

    assert User.objects.filter(username=username).exists()
