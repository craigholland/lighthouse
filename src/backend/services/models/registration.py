"""Own registration service output around a Pydantic account representation.

The Pydantic field deliberately keeps this native wrapper outside the pure
domain. Changing that field into a domain result would require a new contract.
"""

from dataclasses import dataclass

from src.backend.services.models.repo_account import RepoAccountModel


@dataclass(frozen=True, slots=True)
class RegistrationResult:
    """An immutable response to one completed owner registration or reconnection.

    Attributes:
        account: Persisted Pydantic account output, including its local UUID.
        already_registered: An existing/recovered metadata row was reused; this
            does not prove the row predated this attempt, since create acknowledgement
            may have been lost before readback recovered its committed row.
        checked_at: Successful registration evidence time in Unix-epoch seconds.
        warning: Optional old-credential cleanup warning, empty on ordinary success.

    This is point-in-time evidence, not a durable connection-health guarantee.
    """

    account: RepoAccountModel
    already_registered: bool
    checked_at: float
    warning: str = ""
