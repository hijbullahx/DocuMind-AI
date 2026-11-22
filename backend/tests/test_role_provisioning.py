"""
Test suite for Compliance Role Provisioning and Access Control (TASK-023).
Verifies:
1. Fresh database provisioning creates 'Compliance Auditors' group and 'documents.can_audit_documents'.
2. Provisioning is completely idempotent.
3. No automatic assignment to ordinary users occurs.
4. Active users assigned to 'Compliance Auditors' are granted access.
5. Users with direct 'documents.can_audit_documents' permission are granted access.
6. Ordinary authenticated users remain strictly denied (403 Forbidden).
7. Inactive users in 'Compliance Auditors' are rejected.
8. Staff and superusers remain authorized independently of group membership.
9. Management command 'provision_compliance_roles' executes successfully.
"""
import os
import uuid
import django
import pytest

os.environ.setdefault("CELERY_TASK_ALWAYS_EAGER", "true")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "documind.settings")
django.setup()

from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from rest_framework import status
from rest_framework.test import APIClient

from apps.documents.models import Document
from apps.documents.permissions import (
    COMPLIANCE_AUDITOR_GROUP,
    COMPLIANCE_AUDITOR_PERM,
)
from apps.documents.provisioning import (
    COMPLIANCE_AUDITOR_PERM_CODENAME,
    provision_compliance_auditors_role,
)


@pytest.mark.django_db
class TestComplianceRoleProvisioning:
    """Verifies the role and permission provisioning mechanism."""

    def test_provision_creates_group_and_permission(self):
        """Fresh provisioning creates the group, permission, and establishes the link."""
        group, perm = provision_compliance_auditors_role()

        assert group.name == COMPLIANCE_AUDITOR_GROUP
        assert perm.codename == COMPLIANCE_AUDITOR_PERM_CODENAME
        assert perm.content_type.app_label == "documents"
        assert perm.content_type.model == "document"
        assert group.permissions.filter(id=perm.id).exists()

    def test_provisioning_is_idempotent(self):
        """Calling provisioning multiple times produces no duplicates or errors."""
        group1, perm1 = provision_compliance_auditors_role()
        group2, perm2 = provision_compliance_auditors_role()
        group3, perm3 = provision_compliance_auditors_role()

        assert group1.id == group2.id == group3.id
        assert perm1.id == perm2.id == perm3.id
        assert Group.objects.filter(name=COMPLIANCE_AUDITOR_GROUP).count() == 1
        assert (
            Permission.objects.filter(
                codename=COMPLIANCE_AUDITOR_PERM_CODENAME,
                content_type__app_label="documents",
            ).count()
            == 1
        )
        assert group1.permissions.filter(id=perm1.id).count() == 1

    def test_management_command_provision_compliance_roles(self):
        """Management command executes and successfully provisions roles."""
        call_command("provision_compliance_roles")
        assert Group.objects.filter(name=COMPLIANCE_AUDITOR_GROUP).exists()
        perm = Permission.objects.get(
            codename=COMPLIANCE_AUDITOR_PERM_CODENAME,
            content_type__app_label="documents",
        )
        group = Group.objects.get(name=COMPLIANCE_AUDITOR_GROUP)
        assert group.permissions.filter(id=perm.id).exists()

    def test_provisioning_does_not_assign_to_ordinary_users(self):
        """Provisioning never automatically assigns groups or permissions to ordinary users."""
        uid = uuid.uuid4().hex[:8]
        ordinary_user = User.objects.create_user(
            username=f"clean_user_{uid}",
            password="testpassword123",
            is_active=True,
            is_staff=False,
            is_superuser=False,
        )

        provision_compliance_auditors_role()

        ordinary_user.refresh_from_db()
        assert ordinary_user.groups.count() == 0
        assert ordinary_user.user_permissions.count() == 0
        assert not ordinary_user.has_perm(COMPLIANCE_AUDITOR_PERM)
        assert not ordinary_user.groups.filter(name=COMPLIANCE_AUDITOR_GROUP).exists()


@pytest.mark.django_db
class TestProvisionedRoleAuthorization:
    """Verifies that provisioned roles accurately enforce access control."""

    @pytest.fixture(autouse=True)
    def ensure_provisioned(self):
        """Ensure roles are provisioned before each test."""
        provision_compliance_auditors_role()

    @pytest.fixture
    def test_document(self):
        """Creates a sample document for authorization testing."""
        uid = uuid.uuid4().hex[:8]
        return Document.objects.create(
            filename=f"provisioning_test_{uid}.pdf",
            file_type="pdf",
            raw_text="Sample text for provisioning authorization test.",
        )

    def test_ordinary_user_denied_access(self, test_document):
        """Ordinary active authenticated users without group or perm are strictly denied (403)."""
        uid = uuid.uuid4().hex[:8]
        user = User.objects.create_user(
            username=f"unpriv_user_{uid}",
            password="testpassword123",
            is_active=True,
        )
        client = APIClient()
        client.force_authenticate(user=user)

        res_list = client.get("/api/documents/")
        assert res_list.status_code == status.HTTP_403_FORBIDDEN

        res_detail = client.get(f"/api/documents/{test_document.id}/")
        assert res_detail.status_code == status.HTTP_403_FORBIDDEN

        res_upload = client.post(
            "/api/documents/",
            data={"filename": f"hack_{uid}.txt", "raw_text": "unauthorized"},
            format="json",
        )
        assert res_upload.status_code == status.HTTP_403_FORBIDDEN

    def test_compliance_auditor_group_member_authorized(self, test_document):
        """User added to the provisioned 'Compliance Auditors' group is authorized (200)."""
        uid = uuid.uuid4().hex[:8]
        user = User.objects.create_user(
            username=f"auditor_user_{uid}",
            password="testpassword123",
            is_active=True,
        )
        auditor_group = Group.objects.get(name=COMPLIANCE_AUDITOR_GROUP)
        user.groups.add(auditor_group)

        client = APIClient()
        client.force_authenticate(user=user)

        res = client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

        res_detail = client.get(f"/api/documents/{test_document.id}/")
        assert res_detail.status_code == status.HTTP_200_OK

    def test_explicit_permission_user_authorized(self, test_document):
        """User with direct 'can_audit_documents' permission (without group) is authorized (200)."""
        uid = uuid.uuid4().hex[:8]
        user = User.objects.create_user(
            username=f"direct_perm_user_{uid}",
            password="testpassword123",
            is_active=True,
        )
        perm = Permission.objects.get(
            codename=COMPLIANCE_AUDITOR_PERM_CODENAME,
            content_type__app_label="documents",
        )
        user.user_permissions.add(perm)

        # Clear cached permissions
        user = User.objects.get(id=user.id)
        assert user.has_perm(COMPLIANCE_AUDITOR_PERM)

        client = APIClient()
        client.force_authenticate(user=user)

        res = client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

    def test_inactive_auditor_rejected(self, test_document):
        """Inactive auditor account is denied access."""
        uid = uuid.uuid4().hex[:8]
        user = User.objects.create_user(
            username=f"inactive_user_{uid}",
            password="testpassword123",
            is_active=False,
        )
        auditor_group = Group.objects.get(name=COMPLIANCE_AUDITOR_GROUP)
        user.groups.add(auditor_group)

        client = APIClient()
        client.force_authenticate(user=user)

        res = client.get("/api/documents/")
        assert res.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)

    def test_staff_admin_authorized_without_group(self, test_document):
        """Staff administrators are authorized without belonging to Compliance Auditors group."""
        uid = uuid.uuid4().hex[:8]
        staff = User.objects.create_user(
            username=f"staff_user_{uid}",
            password="testpassword123",
            is_active=True,
            is_staff=True,
        )
        client = APIClient()
        client.force_authenticate(user=staff)

        res = client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK

    def test_superuser_authorized_without_group(self, test_document):
        """Superusers are authorized across all operations."""
        uid = uuid.uuid4().hex[:8]
        super_user = User.objects.create_superuser(
            username=f"super_user_{uid}",
            password="testpassword123",
            email=f"super_{uid}@documind.test",
        )
        client = APIClient()
        client.force_authenticate(user=super_user)

        res = client.get("/api/documents/")
        assert res.status_code == status.HTTP_200_OK
