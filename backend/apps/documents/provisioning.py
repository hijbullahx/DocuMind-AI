"""
Role and permission provisioning logic for DocuMind-AI.
Implements idempotent provisioning of the 'Compliance Auditors' group
and the 'documents.can_audit_documents' permission.
"""
import logging
from typing import Any, Optional, Tuple

logger = logging.getLogger(__name__)

COMPLIANCE_AUDITOR_GROUP = "Compliance Auditors"
COMPLIANCE_AUDITOR_PERM_CODENAME = "can_audit_documents"
COMPLIANCE_AUDITOR_PERM = "documents.can_audit_documents"
COMPLIANCE_AUDITOR_PERM_NAME = "Can audit documents and compliance reconciliations"
DOCUMENTS_APP_LABEL = "documents"
DOCUMENT_MODEL_NAME = "document"


def provision_compliance_auditors_role(apps_registry: Optional[Any] = None) -> Tuple[Any, Any]:
    """
    Idempotently creates the 'Compliance Auditors' group and attaches the
    'documents.can_audit_documents' permission.

    Args:
        apps_registry: Optional Django apps registry (passed during migrations via apps.get_model).
                       When None, imports directly from django.contrib and models.

    Returns:
        Tuple of (group_instance, permission_instance).
    """
    if apps_registry is not None:
        ContentType = apps_registry.get_model("contenttypes", "ContentType")
        Permission = apps_registry.get_model("auth", "Permission")
        Group = apps_registry.get_model("auth", "Group")
    else:
        from django.contrib.auth.models import Group, Permission
        from django.contrib.contenttypes.models import ContentType

    # 1. Ensure ContentType exists for Document model
    content_type, _ = ContentType.objects.get_or_create(
        app_label=DOCUMENTS_APP_LABEL,
        model=DOCUMENT_MODEL_NAME,
    )

    # 2. Ensure Permission exists
    permission, perm_created = Permission.objects.get_or_create(
        codename=COMPLIANCE_AUDITOR_PERM_CODENAME,
        content_type=content_type,
        defaults={"name": COMPLIANCE_AUDITOR_PERM_NAME},
    )
    if not perm_created and permission.name != COMPLIANCE_AUDITOR_PERM_NAME:
        permission.name = COMPLIANCE_AUDITOR_PERM_NAME
        permission.save(update_fields=["name"])

    # 3. Ensure 'Compliance Auditors' Group exists
    group, group_created = Group.objects.get_or_create(name=COMPLIANCE_AUDITOR_GROUP)

    # 4. Attach permission to group if not already attached
    if not group.permissions.filter(id=permission.id).exists():
        group.permissions.add(permission)
        logger.info(
            f"[Provisioning] Attached permission '{COMPLIANCE_AUDITOR_PERM_CODENAME}' "
            f"to group '{COMPLIANCE_AUDITOR_GROUP}'."
        )

    logger.info(
        f"[Provisioning] Verified role '{COMPLIANCE_AUDITOR_GROUP}' "
        f"(group_created={group_created}, perm_created={perm_created})."
    )
    return group, permission
