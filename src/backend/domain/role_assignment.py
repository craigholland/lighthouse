"""Own retained Runtime occupancy of a ProjectRole, independently of connectivity."""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from uuid import UUID

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import MessageInvariantError


@dataclass(frozen=True, slots=True)
class RoleAssignment:
    """A persistent historical association with its own application-generated UUID.

    One open assignment per role and one per Runtime globally are persistence
    constraints. Closed assignments remain available for historical evidence;
    they confer no current Project authority. Connectivity does not close one.
    """

    uid: UUID
    project_role_uid: UUID
    runtime_uid: UUID
    assigned_datetime: datetime
    released_datetime: datetime | None = None

    def __post_init__(self) -> None:
        """Retain UTC association history with a nonnegative occupancy interval."""
        for at in (self.assigned_datetime, self.released_datetime):
            if at is not None and (at.tzinfo is None or at.utcoffset() != timedelta(0)):
                raise MessageInvariantError(error_messages.ASSIGNMENT_TIMESTAMPS_MUST_BE_TIMEZONE_AWARE_UTC)
        if self.released_datetime is not None and self.released_datetime < self.assigned_datetime:
            raise MessageInvariantError(error_messages.ROLE_RELEASE_CANNOT_PREDATE_ASSIGNMENT)

    @property
    def active(self) -> bool:
        """Whether this retained association currently occupies its role."""
        return self.released_datetime is None

    def release(self, when: datetime) -> "RoleAssignment":
        """Close occupancy once, preserving its original identity and interval."""
        return replace(self, released_datetime=when) if self.active else self
