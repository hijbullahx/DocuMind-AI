"""
Management command to provision or verify the 'Compliance Auditors' group
and 'documents.can_audit_documents' permission.
"""
from django.core.management.base import BaseCommand
from apps.documents.provisioning import provision_compliance_auditors_role


class Command(BaseCommand):
    help = "Idempotently provisions the Compliance Auditors group and can_audit_documents permission."

    def handle(self, *args, **options):
        group, perm = provision_compliance_auditors_role()
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully provisioned group '{group.name}' with permission '{perm.content_type.app_label}.{perm.codename}'."
            )
        )
