"""Map fresh PostgreSQL authority with Node's restricted SQL privileges."""

from uuid import UUID

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.errors.registry import RegistryNotFoundError
from src.backend.domain.registry import Node
from src.backend.domain.runtime_credential import RuntimePossession
from src.backend.domain.runtime_participation import NodeConfiguration, RuntimeAuthority
from src.backend.infrastructure.database.models.registry_records import AgentRuntimeRecord, NodeRecord, RuntimeCredentialRecord
from src.backend.infrastructure.database.repositories._operations import operation
from src.backend.infrastructure.database.repositories.registry_repository import RegistryRepository


class NodeRepository:
    """Read registry authority and write only Node-owned desired mode/proof facts."""

    def __init__(self, session: Session) -> None:
        """Share the caller's explicit transaction, not a global Session."""
        self._session = session
        self._registry = RegistryRepository(session)

    def get_configuration(self, *, for_update: bool = False) -> NodeConfiguration | None:
        """Read the one persisted Node identity and its current desired mode."""
        with operation(self._session):
            query = select(NodeRecord.uid, NodeRecord.machine_uid, NodeRecord.desired_mode)
            if for_update:
                query = query.with_for_update()
            row = self._session.execute(query).one_or_none()
            return None if row is None else NodeConfiguration(Node(row.uid, row.machine_uid), NodeAvailability(row.desired_mode))

    def save_mode(self, node_uid: UUID, mode: NodeAvailability) -> None:
        """Stage only this Node's desired mode; the Service owns audit and commit."""
        with operation(self._session):
            result = self._session.execute(update(NodeRecord).where(NodeRecord.uid == node_uid)
                                           .values(desired_mode=mode.value).returning(NodeRecord.uid))
            if result.scalar_one_or_none() is None:
                raise RegistryNotFoundError(error_messages.NODE_DOES_NOT_EXIST)

    def get_authority(self, runtime_uid: UUID) -> RuntimeAuthority | None:
        """Assemble fresh Runtime and public credential facts in the caller's scope."""
        runtime = self._registry.get_runtime(runtime_uid)
        if runtime is None:
            return None
        credential = None if runtime.credential_ref is None else self._registry.get_credential(runtime.credential_ref)
        return RuntimeAuthority(runtime, credential)

    def record_possession(self, evidence: RuntimePossession) -> bool:
        """Condition the proof write on current enabled, nonrevoked local authority."""
        c = RuntimeCredentialRecord
        with operation(self._session):
            result = self._session.execute(
                update(c).where(
                    c.uid == evidence.credential_uid, c.runtime_uid == evidence.runtime_uid,
                    c.revoked_datetime.is_(None), _current_pair(admission=True),
                ).values(last_proven_datetime=evidence.established_datetime).returning(c.uid)
            )
            return result.scalar_one_or_none() is not None

    def get_possession(self, runtime_uid: UUID, credential_uid: UUID) -> RuntimePossession | None:
        """Return proof only when the matching Runtime/key remain eligible."""
        c = RuntimeCredentialRecord
        with operation(self._session):
            stamp = self._session.scalar(select(c.last_proven_datetime).where(
                c.uid == credential_uid, c.runtime_uid == runtime_uid, c.revoked_datetime.is_(None),
                _current_pair(admission=False),
            ))
            return None if stamp is None else RuntimePossession(runtime_uid, credential_uid, stamp)


def _current_pair(*, admission: bool):
    """Build an eligibility check without requesting Backend-owned row locks."""
    r, c, n = AgentRuntimeRecord, RuntimeCredentialRecord, NodeRecord
    statement = select(r.uid).join(n, n.uid == r.node_uid).where(
        r.uid == c.runtime_uid, r.credential_ref == c.uid, r.lifecycle == "ENABLED",
    ).correlate(c)
    if admission:
        statement = statement.where(n.desired_mode == "ENABLED")
    return exists(statement)
