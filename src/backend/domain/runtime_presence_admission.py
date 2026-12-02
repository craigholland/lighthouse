"""Apply the approved A1 issuance window without using wall time from clients."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from src.backend.domain.errors.runtime_presence import PresenceAdmissionExhaustedError, PresenceAdmissionHeldError

PRESENCE_ISSUANCE_LIMIT = 600
PRESENCE_SIGNED_LIMIT = 1200
PRESENCE_OPEN_LIMIT = 400
COMBINED_PAIR_OPEN_LIMIT = 4
PRESENCE_WINDOW = timedelta(minutes=1)


@dataclass(frozen=True, slots=True)
class PresenceIssuanceWindow:
    """Represent the sorted bounded issuance timestamps of one durable scope."""

    accepted: tuple[datetime, ...] = ()

    def __post_init__(self) -> None:
        """Reject broken persisted windows rather than clearing their charge history."""
        if (len(self.accepted) > PRESENCE_ISSUANCE_LIMIT
                or any(value.tzinfo is None or value.utcoffset() is None for value in self.accepted)
                or any(later < earlier for earlier, later in zip(self.accepted, self.accepted[1:]))):
            raise PresenceAdmissionHeldError()

    def charge(self, now: datetime) -> PresenceIssuanceWindow:
        """Return one new immutable charge, preserving the canonical rolling boundary.

        Duplicate A1 lookups already resolved to a retained descriptor do not
        call this method. A failed or rolled-back allocation does not store it.
        """
        if now.tzinfo is None or now.utcoffset() is None or self.accepted and now < self.accepted[-1]:
            raise PresenceAdmissionHeldError()
        live = tuple(value for value in self.accepted if value > now - PRESENCE_WINDOW)
        if len(live) >= PRESENCE_ISSUANCE_LIMIT:
            raise PresenceAdmissionExhaustedError()
        return PresenceIssuanceWindow(live + (now,))


def require_presence_slot(*, presence_open: int, presence_pair: int, legacy_pair: int) -> None:
    """Enforce separate global presence capacity and the four-proof shared pair limit."""
    if (any(type(count) is not int or count < 0 for count in (presence_open, presence_pair, legacy_pair))):
        raise PresenceAdmissionHeldError()
    if presence_open >= PRESENCE_OPEN_LIMIT or presence_pair + legacy_pair >= COMBINED_PAIR_OPEN_LIMIT:
        raise PresenceAdmissionExhaustedError()
