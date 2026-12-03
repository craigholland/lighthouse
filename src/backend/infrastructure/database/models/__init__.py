"""Collect infrastructure ORM mappings for Alembic metadata inspection."""

from src.backend.infrastructure.database.models.authorization_binding_record import AuthorizationBindingRecord
from src.backend.infrastructure.database.models.project_record import ProjectRecord
from src.backend.infrastructure.database.models.repo_account_record import RepoAccountRecord

from src.backend.infrastructure.database.models.owner_audit_record import OwnerAuditRecord
from src.backend.infrastructure.database.models.owner_security_record import InstallationSecurityRecord, OwnerRecord

from src.backend.infrastructure.database.models.owner_session_record import OwnerSessionRecord

from src.backend.infrastructure.database.models.owner_ceremony_record import OwnerAuthenticatorRecord, OwnerLoginChallengeRecord

from src.backend.infrastructure.database.models.owner_grant_record import OwnerGrantRecord

from src.backend.infrastructure.database.models.owner_operator_record import OwnerOperatorRecord

from src.backend.infrastructure.database.models.registry_records import (
    AgentRecord, AssociationRecord, MachineRecord, RuntimeRecord,
)

from src.backend.infrastructure.database.models.runtime_authority_records import (
    RuntimeAuthenticationKeyRecord,
    MachineCertificateRecord,
    RuntimeKeyTransitionRecord,
    EnrollmentAuthorizationRecord,
    RuntimeAuthenticationOperationRecord,
    RuntimeAuthenticationChallengeRecord,
    RuntimeSessionRecord,
    RuntimeCredentialRetirementRecord,
    RuntimeRecoveryRecord,
)

from src.backend.infrastructure.database.models.runtime_presence_records import (
    RuntimeIntegrationRecord, RuntimeSessionPresenceRecord, RuntimePresenceAdmissionRecord, RuntimePresenceChallengeRecord,
    RuntimeObservationRecord,
)

from src.backend.infrastructure.database.models import capability_records

__all__ = ["RuntimePresenceAdmissionRecord", "RuntimePresenceChallengeRecord", "RuntimeIntegrationRecord", "RuntimeSessionPresenceRecord", "RuntimeRecoveryRecord", "RuntimeAuthenticationKeyRecord", "MachineCertificateRecord", "RuntimeKeyTransitionRecord", "EnrollmentAuthorizationRecord", "RuntimeAuthenticationOperationRecord", "RuntimeAuthenticationChallengeRecord", "RuntimeSessionRecord", "RuntimeCredentialRetirementRecord", "AgentRecord", "AssociationRecord", "MachineRecord", "RuntimeRecord", "OwnerOperatorRecord", "OwnerGrantRecord", "OwnerAuthenticatorRecord", "OwnerLoginChallengeRecord", "OwnerSessionRecord", "InstallationSecurityRecord", "OwnerAuditRecord", "OwnerRecord", "AuthorizationBindingRecord", "ProjectRecord", "RepoAccountRecord"]
