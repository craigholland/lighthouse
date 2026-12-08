"""Own attributable administrative facts without an Owner-login subsystem."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class OwnerAuthority:
    """Caller evidence supplied by the authenticated native boundary, not a request.

    Attributes:
        actor: Safe local Owner label used for audit attribution.

    Construct this only after native-client authority has been established. It
    is not an Owner Session, a credential, or an Agent-accessible Boolean flag.
    """

    actor: str = "Owner"


@dataclass(frozen=True, slots=True)
class AdministrativeAudit:
    """One consequential action, persisted atomically with its administrative change.

    Attributes:
        uid: Application-generated independent record identity.
        action: Specific administrative operation, not a framework event name.
        actor: Safe Owner attribution supplied by the application boundary.
        resource_uid: Identity affected by the action.
        created_datetime: Timezone-aware UTC action time.
        detail: Safe description; never credentials, download handles or key bytes.
    """

    uid: UUID
    action: str
    actor: str
    resource_uid: UUID
    created_datetime: datetime
    detail: str = ""
