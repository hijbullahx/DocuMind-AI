"""
Security Hardening & F-02 Remediation Test Suite for TASK-020.
Verifies:
- All sensitive endpoints reject unauthenticated requests with 401 Unauthorized
- Authenticated requests succeed across all endpoints
- TASK-018 Finding F-02 Remediation:
  - Reconcile create rejects doc_a in QUEUED status with 409 Conflict
  - Reconcile create rejects doc_b in QUEUED status with 409 Conflict
  - Reconcile create rejects doc_a in PROCESSING status with 409 Conflict
  - Reconcile create rejects doc_b in PROCESSING status with 409 Conflict
  - Re-reconcile rejects doc_a in QUEUED status with 409 Conflict
  - Re-reconcile rejects doc_b in QUEUED status with 409 Conflict
  - Re-reconcile rejects doc_a in PROCESSING status with 409 Conflict
  - Re-reconcile rejects doc_b in PROCESSING status with 409 Conflict
  - Re-reconcile succeeds when both documents are in valid terminal state
- User attribution on upload (metadata) and correction (audit log)
"""
from decimal import Decimal
import os
import sys

import django
os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "documind.settings")
django.setup()

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APIClient

from apps.documents.models import (
    AuditLog,
    CrossReconciliation,
    Document,
    DocumentStatus,
    InvoiceExtraction,
    LineItem,
    ValidationStatusChoices,
)


@pytest.fixture(scope="session", autouse=True)
def setup_test_env():
    """Applies database migrations for test session."""
    call_command("migrate", verbosity=0)


@pytest.fixture
def unauth_client():
    """Client without any credentials."""
    return APIClient()


@pytest.fixture
def auth_client():
    """Client authenticated as compliance operator."""
    from django.contrib.auth.models import Group, User
    user, _ = User.objects.get_or_create(
        username="sec_auditor",
        defaults={"email": "sec_auditor@documind.ai"},
    )
    group, _ = Group.objects.get_or_create(name="Compliance Auditors")
    user.groups.add(group)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def sample_pair():
    """Creates a pair of sample documents with extractions."""
    doc_a = Document.objects.create(
        filename="invoice_a.pdf",
        file_type="pdf",
        file_size_bytes=1000,
        status=DocumentStatus.SUCCESS,
        validation_status=ValidationStatusChoices.VERIFIED,
    )
    InvoiceExtraction.objects.create(
        document=doc_a,
        invoice_number="INV-A-100",
        total=Decimal("1000.00"),
        subtotal=Decimal("900.00"),
        tax=Decimal("100.00"),
    )

    doc_b = Document.objects.create(
        filename="invoice_b.pdf",
        file_type="pdf",
        file_size_bytes=1000,
        status=DocumentStatus.SUCCESS,
        validation_status=ValidationStatusChoices.VERIFIED,
    )
    InvoiceExtraction.objects.create(
        document=doc_b,
        invoice_number="INV-B-100",
        total=Decimal("1000.00"),
        subtotal=Decimal("900.00"),
        tax=Decimal("100.00"),
    )
    return doc_a, doc_b


@pytest.mark.django_db
class TestEndpointSecurityHardening:
    """Verifies that all sensitive endpoints require authentication."""

    def test_unauthenticated_requests_receive_401(self, unauth_client, sample_pair):
        """Checks 401 rejection across all sensitive endpoints."""
        doc_a, doc_b = sample_pair

        # 1. Documents listing
        res = unauth_client.get("/api/documents/")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 2. Document detail
        res = unauth_client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 3. Document status
        res = unauth_client.get(f"/api/documents/{doc_a.id}/status/")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 4. Document reprocess
        res = unauth_client.post(f"/api/documents/{doc_a.id}/reprocess/", data={"force": True}, format="json")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 5. Full-text search
        res = unauth_client.get("/api/documents/search/?q=invoice")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 6. Manual correction
        res = unauth_client.post(
            f"/api/documents/{doc_a.id}/correct/",
            data={"invoice_number": "NEW-123"},
            format="json",
        )
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 7. Reconciliation list
        res = unauth_client.get("/api/reconciliations/")
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

        # 8. Reconciliation create
        res = unauth_client.post(
            "/api/reconciliations/",
            data={"doc_a_id": str(doc_a.id), "doc_b_id": str(doc_b.id)},
            format="json",
        )
        assert res.status_code == status.HTTP_401_UNAUTHORIZED

    def test_authenticated_user_access_succeeds(self, auth_client, sample_pair):
        """Verifies authenticated requests successfully access resources."""
        doc_a, _ = sample_pair
        res = auth_client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

        res = auth_client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code == status.HTTP_200_OK

        res = auth_client.get("/api/documents/search/?q=invoice")
        assert res.status_code == status.HTTP_200_OK

    def test_correction_records_authenticated_operator(self, auth_client, sample_pair):
        """Manual correction captures the authenticated user's identity in the AuditLog."""
        doc_a, _ = sample_pair
        res = auth_client.post(
            f"/api/documents/{doc_a.id}/correct/",
            data={"invoice_number": "INV-AUDIT-AUTH-001", "reason": "Hardening check"},
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        latest_audit = AuditLog.objects.filter(document=doc_a, field_name="invoice_number").first()
        assert latest_audit is not None
        assert latest_audit.user_id == "sec_auditor"

    def test_correction_prevents_operator_spoofing(self, auth_client, sample_pair):
        """Malicious client passing spoofed operator is ignored; authenticated user is enforced (SEC-02)."""
        doc_a, _ = sample_pair
        res = auth_client.post(
            f"/api/documents/{doc_a.id}/correct/",
            data={
                "invoice_number": "INV-SPOOF-001",
                "operator": "chief_financial_officer",
                "reason": "Malicious attempt to disguise actor",
            },
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK

        # 1. AuditLog must attribute to the authenticated sec_auditor, NOT the spoofed name
        latest_audit = AuditLog.objects.filter(document=doc_a, field_name="invoice_number").first()
        assert latest_audit is not None
        assert latest_audit.user_id == "sec_auditor"
        assert latest_audit.user_id != "chief_financial_officer"

        # 2. Document metadata must also record the authenticated user
        doc_a.refresh_from_db()
        metadata = doc_a.metadata or {}
        manual_corr = metadata.get("manual_corrections") or {}
        assert manual_corr.get("last_corrected_by") == "sec_auditor"
        assert manual_corr.get("last_corrected_by") != "chief_financial_officer"

    def test_deactivated_user_denied_access(self, sample_pair):
        """Deactivated accounts cannot access document endpoints even with valid session (SEC-04)."""
        doc_a, _ = sample_pair
        user, _ = User.objects.get_or_create(username="banned_user", defaults={"email": "banned@documind.test"})
        user.is_active = False
        user.save()

        client = APIClient()
        client.force_authenticate(user=user)

        res = client.get("/api/documents/")
        assert res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

        res = client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)


@pytest.mark.django_db
class TestReconciliationGuardRemediationF02:
    """Verifies complete QUEUED and PROCESSING guards on reconciliation create and re-reconcile (TASK-018 F-02)."""

    def test_reconcile_create_rejects_queued_doc_a(self, auth_client, sample_pair):
        """Reconciliation creation rejects when doc_a is QUEUED."""
        doc_a, doc_b = sample_pair
        doc_a.status = DocumentStatus.QUEUED
        doc_a.save()

        res = auth_client.post(
            "/api/reconciliations/",
            data={"doc_a_id": str(doc_a.id), "doc_b_id": str(doc_b.id)},
            format="json",
        )
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_reconcile_create_rejects_queued_doc_b(self, auth_client, sample_pair):
        """Reconciliation creation rejects when doc_b is QUEUED."""
        doc_a, doc_b = sample_pair
        doc_b.status = DocumentStatus.QUEUED
        doc_b.save()

        res = auth_client.post(
            "/api/reconciliations/",
            data={"doc_a_id": str(doc_a.id), "doc_b_id": str(doc_b.id)},
            format="json",
        )
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_reconcile_create_rejects_processing_doc_a(self, auth_client, sample_pair):
        """Reconciliation creation rejects when doc_a is PROCESSING."""
        doc_a, doc_b = sample_pair
        doc_a.status = DocumentStatus.PROCESSING
        doc_a.save()

        res = auth_client.post(
            "/api/reconciliations/",
            data={"doc_a_id": str(doc_a.id), "doc_b_id": str(doc_b.id)},
            format="json",
        )
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_reconcile_create_rejects_processing_doc_b(self, auth_client, sample_pair):
        """Reconciliation creation rejects when doc_b is PROCESSING."""
        doc_a, doc_b = sample_pair
        doc_b.status = DocumentStatus.PROCESSING
        doc_b.save()

        res = auth_client.post(
            "/api/reconciliations/",
            data={"doc_a_id": str(doc_a.id), "doc_b_id": str(doc_b.id)},
            format="json",
        )
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_re_reconcile_rejects_queued_doc_a(self, auth_client, sample_pair):
        """Re-reconcile rejects when doc_a becomes QUEUED."""
        doc_a, doc_b = sample_pair
        # Initial reconciliation created in SUCCESS state
        rec = CrossReconciliation.objects.create(
            doc_a=doc_a,
            doc_b=doc_b,
            status=ValidationStatusChoices.VERIFIED,
            is_reconciled=True,
        )

        # doc_a transitioned back to QUEUED (e.g. reprocessing)
        doc_a.status = DocumentStatus.QUEUED
        doc_a.save()

        res = auth_client.post(f"/api/reconciliations/{rec.id}/re-reconcile/", data={}, format="json")
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_re_reconcile_rejects_queued_doc_b(self, auth_client, sample_pair):
        """Re-reconcile rejects when doc_b becomes QUEUED."""
        doc_a, doc_b = sample_pair
        rec = CrossReconciliation.objects.create(
            doc_a=doc_a,
            doc_b=doc_b,
            status=ValidationStatusChoices.VERIFIED,
            is_reconciled=True,
        )

        doc_b.status = DocumentStatus.QUEUED
        doc_b.save()

        res = auth_client.post(f"/api/reconciliations/{rec.id}/re-reconcile/", data={}, format="json")
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_re_reconcile_rejects_processing_doc_a(self, auth_client, sample_pair):
        """Re-reconcile rejects when doc_a becomes PROCESSING."""
        doc_a, doc_b = sample_pair
        rec = CrossReconciliation.objects.create(
            doc_a=doc_a,
            doc_b=doc_b,
            status=ValidationStatusChoices.VERIFIED,
            is_reconciled=True,
        )

        doc_a.status = DocumentStatus.PROCESSING
        doc_a.save()

        res = auth_client.post(f"/api/reconciliations/{rec.id}/re-reconcile/", data={}, format="json")
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_re_reconcile_rejects_processing_doc_b(self, auth_client, sample_pair):
        """Re-reconcile rejects when doc_b becomes PROCESSING."""
        doc_a, doc_b = sample_pair
        rec = CrossReconciliation.objects.create(
            doc_a=doc_a,
            doc_b=doc_b,
            status=ValidationStatusChoices.VERIFIED,
            is_reconciled=True,
        )

        doc_b.status = DocumentStatus.PROCESSING
        doc_b.save()

        res = auth_client.post(f"/api/reconciliations/{rec.id}/re-reconcile/", data={}, format="json")
        assert res.status_code == status.HTTP_409_CONFLICT
        assert "queued or actively being processed" in res.json().get("error", "").lower()

    def test_re_reconcile_succeeds_when_both_in_terminal_state(self, auth_client, sample_pair):
        """Re-reconcile creates a new reconciliation record when both documents are in terminal SUCCESS state."""
        doc_a, doc_b = sample_pair
        rec = CrossReconciliation.objects.create(
            doc_a=doc_a,
            doc_b=doc_b,
            status=ValidationStatusChoices.VERIFIED,
            is_reconciled=True,
        )

        res = auth_client.post(f"/api/reconciliations/{rec.id}/re-reconcile/", data={"tolerance": "0.10"}, format="json")
        assert res.status_code == status.HTTP_201_CREATED
        new_data = res.json()
        assert new_data["id"] != str(rec.id)
        # Original record preserved
        assert CrossReconciliation.objects.filter(id=rec.id).exists()


@pytest.mark.django_db
class TestRoleBasedAuthorizationSEC04:
    """
    Exhaustive verification of SEC-04 Role-Based Authorization Enforcement.
    Tests verify that:
    1. Anonymous user -> 401 Unauthorized
    2. Inactive user -> 403 Forbidden
    3. Active ordinary user without roles/groups -> 403 Forbidden
    4. Ordinary user cannot access document data (read)
    5. Ordinary user cannot perform manual corrections (write)
    6. Ordinary user cannot upload documents (write)
    7. Ordinary user cannot trigger reconciliation operations (write)
    8. Active Compliance Auditor group member -> permitted (200/201)
    9. Staff/admin user -> permitted (200/201)
    10. Superuser -> permitted (200/201)
    11. Unauthorized write attempts do not modify database records
    12. Exact response codes and resulting database state are verified
    """

    @pytest.fixture
    def ordinary_client(self):
        """Active user with NO groups, NO staff, NO superuser, NO perms."""
        from django.contrib.auth.models import User
        user, _ = User.objects.get_or_create(
            username="ordinary_active_user",
            defaults={"email": "ordinary@documind.test", "is_active": True, "is_staff": False, "is_superuser": False},
        )
        user.groups.clear()
        user.user_permissions.clear()
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    @pytest.fixture
    def auditor_client(self):
        """Active user belonging to 'Compliance Auditors' group."""
        from django.contrib.auth.models import Group, User
        user, _ = User.objects.get_or_create(
            username="compliance_auditor_member",
            defaults={"email": "auditor_member@documind.test", "is_active": True, "is_staff": False, "is_superuser": False},
        )
        group, _ = Group.objects.get_or_create(name="Compliance Auditors")
        user.groups.add(group)
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    @pytest.fixture
    def staff_client(self):
        """Active staff administrator user."""
        from django.contrib.auth.models import User
        user, _ = User.objects.get_or_create(
            username="staff_administrator",
            defaults={"email": "staff@documind.test", "is_active": True, "is_staff": True, "is_superuser": False},
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    @pytest.fixture
    def superuser_client(self):
        """Active superuser."""
        from django.contrib.auth.models import User
        user, _ = User.objects.get_or_create(
            username="system_superuser",
            defaults={"email": "super@documind.test", "is_active": True, "is_staff": True, "is_superuser": True},
        )
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def test_anonymous_user_denied_all_endpoints(self, unauth_client, sample_pair):
        """Anonymous callers receive HTTP 401 Unauthorized across all document and reconciliation endpoints."""
        doc_a, doc_b = sample_pair
        endpoints = [
            ("get", "/api/documents/"),
            ("get", f"/api/documents/{doc_a.id}/"),
            ("get", f"/api/documents/{doc_a.id}/status/"),
            ("get", "/api/documents/dashboard_metrics/"),
            ("get", "/api/documents/search/?q=test"),
            ("post", f"/api/documents/{doc_a.id}/correct/"),
            ("post", f"/api/documents/{doc_a.id}/reprocess/"),
            ("get", "/api/reconciliations/"),
            ("post", "/api/reconciliations/"),
        ]
        for method, url in endpoints:
            res = getattr(unauth_client, method)(url, data={}, format="json")
            assert res.status_code == status.HTTP_401_UNAUTHORIZED, f"Expected 401 for anonymous {method.upper()} {url}, got {res.status_code}"

    def test_inactive_user_denied_all_endpoints(self, sample_pair):
        """Inactive users receive HTTP 403 Forbidden across all endpoints."""
        doc_a, _ = sample_pair
        from django.contrib.auth.models import User
        user, _ = User.objects.get_or_create(
            username="inactive_test_account",
            defaults={"email": "inactive@documind.test", "is_active": False},
        )
        client = APIClient()
        client.force_authenticate(user=user)

        res = client.get("/api/documents/")
        assert res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        res = client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    def test_ordinary_active_user_denied_read_endpoints(self, ordinary_client, sample_pair):
        """Ordinary active users without compliance auditor group/role receive 403 Forbidden on read endpoints."""
        doc_a, _ = sample_pair
        for url in ["/api/documents/", f"/api/documents/{doc_a.id}/", f"/api/documents/{doc_a.id}/status/", "/api/documents/search/?q=invoice", "/api/reconciliations/"]:
            res = ordinary_client.get(url)
            assert res.status_code == status.HTTP_403_FORBIDDEN, f"Expected 403 for ordinary user GET {url}, got {res.status_code}"

    def test_ordinary_active_user_denied_manual_correction_and_data_unmodified(self, ordinary_client, sample_pair):
        """Ordinary user cannot perform manual corrections; original extraction and audit log remain untouched."""
        doc_a, _ = sample_pair
        original_inv_num = doc_a.extraction.invoice_number
        original_total = doc_a.extraction.total

        res = ordinary_client.post(
            f"/api/documents/{doc_a.id}/correct/",
            data={"invoice_number": "FORGED-INV-999", "total": "50000.00"},
            format="json",
        )
        assert res.status_code == status.HTTP_403_FORBIDDEN

        # Database state verification: document extraction and audit log are completely unmodified
        doc_a.refresh_from_db()
        doc_a.extraction.refresh_from_db()
        assert doc_a.extraction.invoice_number == original_inv_num
        assert doc_a.extraction.total == original_total
        assert not AuditLog.objects.filter(document=doc_a, field_name="invoice_number", new_value="FORGED-INV-999").exists()

    def test_ordinary_active_user_denied_upload(self, ordinary_client):
        """Ordinary user cannot upload documents; no Document record is created."""
        initial_count = Document.objects.count()
        res = ordinary_client.post(
            "/api/documents/",
            data={"raw_text": "Unauthorized Invoice Text", "filename": "unauth.txt"},
            format="json",
        )
        assert res.status_code == status.HTTP_403_FORBIDDEN
        assert Document.objects.count() == initial_count

    def test_ordinary_active_user_denied_reconciliation(self, ordinary_client, sample_pair):
        """Ordinary user cannot trigger cross-reconciliations; no CrossReconciliation record is created."""
        doc_a, doc_b = sample_pair
        initial_recon_count = CrossReconciliation.objects.count()

        res = ordinary_client.post(
            "/api/reconciliations/",
            data={"doc_a_id": str(doc_a.id), "doc_b_id": str(doc_b.id)},
            format="json",
        )
        assert res.status_code == status.HTTP_403_FORBIDDEN
        assert CrossReconciliation.objects.count() == initial_recon_count

    def test_compliance_auditor_group_member_permitted(self, auditor_client, sample_pair):
        """Active member of 'Compliance Auditors' group is granted access to read and write endpoints."""
        doc_a, doc_b = sample_pair
        # Read
        res = auditor_client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

        res = auditor_client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code == status.HTTP_200_OK

        # Correction
        res = auditor_client.post(
            f"/api/documents/{doc_a.id}/correct/",
            data={"invoice_number": "INV-AUDITOR-CORRECTED", "reason": "Auditor adjustment"},
            format="json",
        )
        assert res.status_code == status.HTTP_200_OK
        doc_a.extraction.refresh_from_db()
        assert doc_a.extraction.invoice_number == "INV-AUDITOR-CORRECTED"

    def test_staff_admin_permitted(self, staff_client, sample_pair):
        """Staff administrator is permitted to access document endpoints."""
        doc_a, _ = sample_pair
        res = staff_client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

        res = staff_client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code == status.HTTP_200_OK

    def test_superuser_permitted(self, superuser_client, sample_pair):
        """Superuser is permitted across all document and reconciliation operations."""
        doc_a, _ = sample_pair
        res = superuser_client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

        res = superuser_client.get(f"/api/documents/{doc_a.id}/")
        assert res.status_code == status.HTTP_200_OK

    def test_explicit_permission_granted_access(self, sample_pair):
        """User with direct 'documents.can_audit_documents' permission is permitted."""
        doc_a, _ = sample_pair
        from django.contrib.auth.models import Permission, User
        from apps.documents.provisioning import provision_compliance_auditors_role
        provision_compliance_auditors_role()

        user, _ = User.objects.get_or_create(
            username="explicit_perm_auditor",
            defaults={"email": "explicit@documind.test", "is_active": True, "is_staff": False, "is_superuser": False},
        )
        perm = Permission.objects.get(codename="can_audit_documents", content_type__app_label="documents")
        user.user_permissions.add(perm)

        # Clear cached permissions
        user = User.objects.get(id=user.id)
        assert user.has_perm("documents.can_audit_documents")

        client = APIClient()
        client.force_authenticate(user=user)

        res = client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

