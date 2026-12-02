"""Native Owner audit values with no arbitrary message or credential fields."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class AuditActor(StrEnum):
    """Describe the verified source of an action without guessing identity."""

    OWNER = "owner"
    OPERATOR = "operator"
    UNVERIFIED = "unverified"


class AuditEventKind(StrEnum):
    """Bound the operations recorded by the Owner security pass."""

    BOOTSTRAP = "bootstrap"
    LOGIN = "login"
    LOGOUT = "logout"
    CHALLENGE_CONSUMED = "challenge_consumed"
    GRANT_CONSUMED = "grant_consumed"
    AUTHENTICATOR_CHANGE = "authenticator_change"
    SESSION_CHANGE = "session_change"
    RECOVERY = "recovery"
    RESTORE_LATCH = "restore_latch"
    OPERATOR_ABANDONED = "operator_abandoned"
    SECURITY_TRANSITION = "security_transition"
    PROJECT_SAVE = "project_save"
    REPO_ACCOUNT_SAVE = "repo_account_save"
    GITHUB_AUTHORIZATION = "github_authorization"
    AGENT_REGISTER = "agent_register"
    AGENT_SUSPEND = "agent_suspend"
    AGENT_REACTIVATE = "agent_reactivate"
    AGENT_RETIRE = "agent_retire"
    RUNTIME_REGISTER = "runtime_register"
    RUNTIME_SUSPEND = "runtime_suspend"
    RUNTIME_REACTIVATE = "runtime_reactivate"
    RUNTIME_RETIRE = "runtime_retire"
    MACHINE_REGISTER = "machine_register"
    MACHINE_SUSPEND = "machine_suspend"
    MACHINE_REACTIVATE = "machine_reactivate"
    MACHINE_RETIRE = "machine_retire"
    ASSOCIATION_CREATE = "association_create"
    ASSOCIATION_REASSIGN = "association_reassign"
    ASSOCIATION_CLOSE = "association_close"


class AuditTarget(StrEnum):
    """Classify the known target of an audit event."""

    INSTALLATION = "installation"
    OWNER = "owner"
    AUTHENTICATOR = "authenticator"
    SESSION = "session"
    CEREMONY = "ceremony"
    PROJECT = "project"
    REPO_ACCOUNT = "repo_account"
    GITHUB_AUTHORIZATION = "github_authorization"
    AGENT = "agent"
    RUNTIME = "runtime"
    MACHINE = "machine"
    ASSOCIATION = "runtime_machine_association"


class AuditOutcome(StrEnum):
    """Distinguish committed actions, admission, and denied or uncertain attempts."""

    ADMITTED = "admitted"
    SUCCEEDED = "succeeded"
    DENIED = "denied"
    FAILED = "failed"
    UNCERTAIN = "uncertain"


class AuditReason(StrEnum):
    """Constrained reason codes, never arbitrary exception or request text."""

    COMPLETED = "completed"
    ADMITTED = "admitted"
    INVALID_PROOF = "invalid_proof"
    STALE_AUTHORITY = "stale_authority"
    RECOVERY_REQUIRED = "recovery_required"
    REPLAY = "replay"
    RATE_LIMITED = "rate_limited"
    EXTERNAL_FAILURE = "external_failure"
    PERSISTENCE_FAILURE = "persistence_failure"
    UNCERTAIN_COMMIT = "uncertain_commit"


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """A typed append request without a caller-supplied timestamp."""

    uid: UUID
    kind: AuditEventKind
    actor: AuditActor
    actor_uid: UUID | None
    target: AuditTarget
    target_uid: UUID | None
    session_uid: UUID | None
    operation_uid: UUID
    outcome: AuditOutcome
    reason: AuditReason


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """Persisted audit entry with a timestamp assigned by PostgreSQL."""

    entry: AuditEntry
    occurred_at: datetime
