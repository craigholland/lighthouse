"""Read current Node proof through its separately authenticated TLS service."""

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import grpc
from google.protobuf.timestamp_pb2 import Timestamp
from lighthouse.node.administration.v1 import administration_pb2 as wire
from lighthouse.node.administration.v1.administration_pb2_grpc import NodeAdministrationServiceStub

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError
from src.backend.domain.runtime_credential import RuntimePossession


class GrpcNodeProofReader:
    """Read the exact Runtime/credential pair with no authentication fallback."""

    def __init__(self, channel: grpc.Channel, token: str) -> None:
        """Retain a verified TLS channel and a protected Backend service bearer."""
        self._stub = NodeAdministrationServiceStub(channel)
        self._metadata = (("authorization", "Bearer " + token),)

    def call_administration(self, method: str, request, *, timeout: float):
        """Send a bounded native operation through the existing verified Node channel."""
        return getattr(self._stub, method)(request, metadata=self._metadata, timeout=timeout)

    def get_possession(self, runtime_uid: UUID, credential_uid: UUID) -> RuntimePossession | None:
        """Expose only authenticated and exactly attributable possession evidence."""
        try:
            value = self._stub.GetPossession(
                wire.GetPossessionRequest(runtime_uid=str(runtime_uid), credential_uid=str(credential_uid)),
                metadata=self._metadata, timeout=5,
            )
            if not value.HasField("possession"):
                return None
            proof = value.possession
            if (proof.runtime_uid, proof.credential_uid) != (str(runtime_uid), str(credential_uid)):
                raise ValueError(error_messages.MISMATCHED_PROOF)
            if not proof.HasField("established_datetime"):
                raise ValueError(error_messages.MISSING_PROOF_TIME)
            return RuntimePossession(runtime_uid, credential_uid, proof.established_datetime.ToDatetime(tzinfo=UTC))
        except (grpc.RpcError, ValueError, OverflowError):
            raise NodeUnavailableError(error_messages.NODE_PROOF_QUERY_IS_UNAVAILABLE) from None

    def clear_runtime_authority(self, runtime_uid: UUID, suspended_datetime: datetime) -> None:
        """Require verified confirmation for precisely the requested transition."""
        stamp = Timestamp()
        stamp.FromDatetime(suspended_datetime)
        try:
            result = self._stub.ClearRuntimeAuthority(wire.ClearRuntimeAuthorityRequest(
                runtime_uid=str(runtime_uid), suspended_datetime=stamp,
            ), metadata=self._metadata, timeout=5)
        except grpc.RpcError as error:
            if error.code() == grpc.StatusCode.FAILED_PRECONDITION:
                raise RegistryConflictError(error_messages.RUNTIME_SUSPENDED_TRANSITION_CHANGED) from None
            raise NodeUnavailableError(error_messages.NODE_AUTHORITY_CLEARING_COULD_NOT_BE_CONFIRMED) from None
        if result.runtime_uid != str(runtime_uid) or not result.HasField("suspended_datetime") or result.suspended_datetime != stamp:
            raise NodeUnavailableError(error_messages.NODE_AUTHORITY_CLEARING_COULD_NOT_BE_CONFIRMED)


@contextmanager
def node_proof_reader(environment: Mapping[str, str]) -> Iterator[GrpcNodeProofReader | None]:
    """Enable the optional proof adapter with explicit protected configuration."""
    prefix = "LIGHTHOUSE_NODE_PROOF_"
    target, ca, token_file = (environment.get(prefix + key, "") for key in ("TARGET", "CA_FILE", "TOKEN_FILE"))
    if not any((target, ca, token_file)):
        yield None
        return
    if not all((target, ca, token_file)) or "/" in target or ":" not in target:
        raise ValueError(error_messages.INCOMPLETE_NODE_PROOF_CONFIGURATION)
    trust = read_configuration_file(ca, 65_536)
    token = read_service_token(token_file).decode("ascii")
    with grpc.secure_channel(target, grpc.ssl_channel_credentials(trust), options=(
        ("grpc.enable_retries", 0), ("grpc.enable_http_proxy", 0),
    )) as channel:
        yield GrpcNodeProofReader(channel, token)


def read_configuration_file(path: str, limit: int) -> bytes:
    """Load a bounded operator file without exposing its path or contents."""
    try:
        with Path(path).open("rb") as stream:
            value = stream.read(limit + 1)
    except OSError:
        raise ValueError(error_messages.REQUIRED_NODE_CONFIGURATION_FILE_IS_UNAVAILABLE) from None
    if not 0 < len(value) <= limit:
        raise ValueError(error_messages.INVALID_NODE_CONFIGURATION_FILE_SIZE)
    return value


def read_service_token(path: str) -> bytes:
    """Read a separately scoped ASCII bearer from a private native file."""
    value = read_configuration_file(path, 258).rstrip(b"\r\n")
    if not 32 <= len(value) <= 256 or any(not 33 <= byte <= 126 for byte in value):
        raise ValueError(error_messages.INVALID_NODE_SERVICE_CREDENTIAL)
    return value
