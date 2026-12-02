"""Owner recovery-gate comparison at the service transaction boundary."""

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.owner_security import (
    InstallationSecurity,
    ReadyOwnerControl,
    SecurityMode,
)


def require_ready_installation(
    control: ReadyOwnerControl, database: InstallationSecurity | None
) -> None:
    """Reject ordinary admission unless control and current database state agree.

    Args:
        control: Fresh validated control-file view obtained outside a transaction.
        database: Row read under the appropriate guard in the caller's transaction,
            including the current database's measured identity.

    Raises:
        OwnerRecoveryRequiredError: The two records cannot authorize admission.

    A match is not Owner authentication. The caller must separately verify the
    Session and operation grant. Consequential writes must repeat the gate in a
    fresh final scope, using the admitted epoch and the conflicting database guard.
    """
    if (
        database is None
        or database.mode is not SecurityMode.READY
        or control.installation_uid != database.installation_uid
        or control.owner_uid != database.owner_uid
        or control.authority_epoch != database.authority_epoch
        or control.database != database.database
    ):
        raise OwnerRecoveryRequiredError()
