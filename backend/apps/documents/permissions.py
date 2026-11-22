"""
Role-based and access control permissions for DocuMind-AI Enterprise Auditor System.
Implements the Shared Enterprise Compliance Auditor authorization model (SEC-04).
"""
from rest_framework import permissions

COMPLIANCE_AUDITOR_GROUP = "Compliance Auditors"
COMPLIANCE_AUDITOR_PERM = "documents.can_audit_documents"


class IsComplianceAuditorOrAdmin(permissions.BasePermission):
    """
    Permission class enforcing enterprise compliance auditor access control (SEC-04).
    - Rejects unauthenticated callers (401 Unauthorized).
    - Rejects deactivated or disabled accounts (403 Forbidden).
    - Grants access strictly to:
        1. Superusers (request.user.is_superuser)
        2. Staff administrators (request.user.is_staff)
        3. Members of the 'Compliance Auditors' group
        4. Users with explicit audit permission ('documents.can_audit_documents')
    - Explicitly DENIES ordinary active users with no qualifying role/group/perm (403 Forbidden).
    """
    message = "Access denied. Caller must be an active compliance auditor (member of 'Compliance Auditors' group) or administrator."

    def has_permission(self, request, view) -> bool:
        if not (request.user and request.user.is_authenticated and request.user.is_active):
            return False

        # 1. Staff and superuser administrators
        if request.user.is_superuser or request.user.is_staff:
            return True

        # 2. Member of Compliance Auditors group
        if request.user.groups.filter(name=COMPLIANCE_AUDITOR_GROUP).exists():
            return True

        # 3. Explicit audit permission
        if request.user.has_perm(COMPLIANCE_AUDITOR_PERM):
            return True

        return False

    def has_object_permission(self, request, view, obj) -> bool:
        return self.has_permission(request, view)
