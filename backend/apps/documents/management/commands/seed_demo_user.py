"""
Management command to idempotently create or update a local demo Compliance Auditor
user for evaluation and local development.

Refuses execution when DEBUG=False unless --force is explicitly provided so
known demo credentials are never accidentally seeded into production.
"""
import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.documents.provisioning import provision_compliance_auditors_role


class Command(BaseCommand):
    help = (
        "Idempotently provisions the Compliance Auditors role and creates a local "
        "demo auditor account for evaluation/development."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--username",
            default=os.environ.get("DOCUMIND_DEMO_USERNAME", "auditor"),
            help="Username for the demo auditor account (default: env DOCUMIND_DEMO_USERNAME or 'auditor').",
        )
        parser.add_argument(
            "--password",
            default=os.environ.get("DOCUMIND_DEMO_PASSWORD", "DemoAuditor2026!"),
            help="Password for the demo auditor account (default: env DOCUMIND_DEMO_PASSWORD or 'DemoAuditor2026!').",
        )
        parser.add_argument(
            "--email",
            default=os.environ.get("DOCUMIND_DEMO_EMAIL", "auditor@documind.local"),
            help="Email address for the demo auditor account.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Allow running even when DEBUG=False (use with extreme caution).",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to seed a demo user when DEBUG=False. "
                "Create users explicitly or pass --force if intentional."
            )

        username = options["username"].strip()
        password = options["password"]
        email = options["email"].strip()

        if not username:
            raise CommandError("Username must not be empty.")
        if not password or len(password) < 8:
            raise CommandError("Password must be at least 8 characters long.")

        group, _ = provision_compliance_auditors_role()
        User = get_user_model()

        user, created = User.objects.get_or_create(
            username=username,
            defaults={
                "email": email,
                "first_name": "Demo",
                "last_name": "Auditor",
                "is_active": True,
            },
        )
        user.email = email
        user.is_active = True
        user.set_password(password)
        user.save()

        if not user.groups.filter(id=group.id).exists():
            user.groups.add(group)

        verb = "Created" if created else "Updated"
        self.stdout.write(
            self.style.SUCCESS(
                f"{verb} demo auditor user '{username}' in group '{group.name}'."
            )
        )
