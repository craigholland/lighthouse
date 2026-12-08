"""Private continuation checkpoint for the manually started LM Studio Runtime."""

from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4

from google.protobuf.json_format import MessageToDict
from lighthouse.common.v1 import communication_pb2 as wire

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.communication import HostReceipt, ReceiptMilestone


class ContextUnavailable(RuntimeError):
    """Stop claiming work without exposing checkpoint or model contents."""


def response_id(value: object) -> str:
    """Require an opaque response ID from the selected Responses endpoint."""
    if not isinstance(value, str) or not value.startswith("resp_") or not 5 < len(value) <= 256:
        raise ContextUnavailable(error_messages.LM_RESPONSE_ID_MISSING)
    if not value.isascii() or not value[5:].replace("_", "").replace("-", "").isalnum():
        raise ContextUnavailable(error_messages.LM_RESPONSE_ID_INVALID)
    return value


@dataclass(frozen=True, slots=True)
class InFlight:
    """Record the exact opaque admission, or a bootstrap/resume without a Message."""

    kind: str
    message_uid: str | None = None
    correlation_uid: str | None = None


@dataclass(frozen=True, slots=True)
class Continuation:
    """Store only provider continuation and Runtime/context binding, never a transcript."""

    runtime_uid: str
    model: str
    endpoint: str
    context_uid: str
    previous_response_id: str | None = None
    in_flight: InFlight | None = None

    @property
    def reference(self) -> str:
        """Render the stable reference independently of provider IDs and Sessions."""
        return f"lm-studio:{self.context_uid}"


def _private(path: Path, *, directory: bool = False) -> None:
    """Refuse links; on POSIX also require owner-only files and directories."""
    info = path.lstat()
    if directory:
        valid = stat.S_ISDIR(info.st_mode)
    else:
        valid = stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if (not valid or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (os.name == "posix" and (info.st_uid != os.geteuid() or info.st_mode & 0o077))):
        raise ContextUnavailable(error_messages.LM_CHECKPOINT_PRIVATE)


@contextmanager
def checkpoint_writer(path: Path):
    """Hold a stable sibling OS lock until model, MCP and Node work is finished."""
    _private(path.parent, directory=True)
    lock = path.with_name(path.name + ".lock")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    try:
        _private(lock)
    except FileNotFoundError:
        pass
    with os.fdopen(os.open(lock, flags, 0o600), "r+b") as handle:
        _private(lock)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            elif os.name == "posix":
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                raise ContextUnavailable(error_messages.LM_CHECKPOINT_LOCK_UNSUPPORTED)
        except OSError:
            raise ContextUnavailable(error_messages.LM_CHECKPOINT_BUSY) from None
        yield Checkpoint(path)
        # Closing the handle releases the OS lock. Never unlink the lock file.


@dataclass(frozen=True, slots=True)
class Checkpoint:
    """Read and atomically replace one record while holding its sibling lock."""

    path: Path

    def open(self, runtime_uid: str, model: str, endpoint: str, *, initialize: bool) -> Continuation:
        """Require explicit initialization; refuse dirty, misbound or missing resume state."""
        try:
            _private(self.path)
        except FileNotFoundError:
            if not initialize:
                raise ContextUnavailable(error_messages.LM_CHECKPOINT_ABSENT) from None
            return Continuation(runtime_uid, model, endpoint, str(uuid4()))
        if initialize:
            raise ContextUnavailable(error_messages.LM_CHECKPOINT_EXISTS)
        try:
            with self.path.open("rb") as file:
                raw = file.read(8193)
            if len(raw) > 8192:
                raise ValueError
            value = Continuation(**json.loads(raw))
            if (str(UUID(value.context_uid)) != value.context_uid
                    or (value.runtime_uid, value.model, value.endpoint) != (runtime_uid, model, endpoint)):
                raise ValueError
        except (TypeError, ValueError, AttributeError):
            raise ContextUnavailable(error_messages.LM_CHECKPOINT_INVALID) from None
        if value.in_flight is not None:
            raise ContextUnavailable(error_messages.LM_CONTEXT_UNCERTAIN)
        response_id(value.previous_response_id)
        return value

    def save(self, value: Continuation) -> None:
        """Flush a same-directory private temporary file before atomic replacement."""
        temporary = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, prefix=".lm-checkpoint-", delete=False) as file:
                temporary = Path(file.name)
                file.write((json.dumps(asdict(value), separators=(",", ":")) + "\n").encode())
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                with suppress(FileNotFoundError):
                    temporary.unlink()

    def begin(self, value: Continuation, marker: InFlight) -> Continuation:
        """Write the marker before any outward request or tool execution for this turn."""
        if value.in_flight is not None:
            raise ContextUnavailable(error_messages.LM_CONTEXT_ACTIVE)
        pending = replace(value, in_flight=marker)
        self.save(pending)
        return pending

    def complete(self, value: Continuation, final_id: str) -> Continuation:
        """Commit the completed provider response before host confirmation is possible."""
        if value.in_flight is None:
            raise ContextUnavailable(error_messages.LM_CHECKPOINT_NO_TURN)
        complete = replace(value, previous_response_id=response_id(final_id), in_flight=None)
        self.save(complete)
        return complete


def offer_input(offer: wire.DeliveryOffer) -> tuple[InFlight, str]:
    """Keep immutable role-safe Message/correlation only; omit host details."""
    marker = InFlight("message", str(UUID(offer.message.uid)), str(UUID(offer.correlation_uid)))
    visible = wire.DeliveryOffer(message=offer.message, correlation_uid=offer.correlation_uid)
    return marker, "LIGHTHOUSE_INPUT " + json.dumps(
        MessageToDict(visible, preserving_proto_field_name=True), ensure_ascii=False, separators=(",", ":"),
    )


def delivered(marker: InFlight) -> HostReceipt:
    """Construct only host delivery for the exact marked Message after completion."""
    if marker.kind != "message" or marker.message_uid is None or marker.correlation_uid is None:
        raise ContextUnavailable(error_messages.LM_CHECKPOINT_NO_MSG)
    return HostReceipt(UUID(marker.message_uid), UUID(marker.correlation_uid), ReceiptMilestone.DELIVERED)
