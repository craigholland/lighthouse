"""Translate Node RPC failures consistently for the three Runtime tool adapters."""

import grpc

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.messaging import SubmissionUncertainError


def submit_outcome_unknown(error: grpc.RpcError) -> bool | None:
    """Read explicit evidence, treating contradictory metadata conservatively."""
    metadata = getattr(error, "trailing_metadata", lambda: ())() or ()
    values = {value for key, value in metadata if key == "lighthouse-outcome-unknown"}
    if "true" in values:
        return True
    return False if values == {"false"} else None


def definite_submit_rejection(error: grpc.RpcError) -> bool:
    """Separate known refusal from a capacity-looking or unrecognized failure."""
    code = error.code()
    return code in (
        grpc.StatusCode.ALREADY_EXISTS, grpc.StatusCode.INVALID_ARGUMENT, grpc.StatusCode.PERMISSION_DENIED,
        grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.NOT_FOUND,
    ) or (code is grpc.StatusCode.RESOURCE_EXHAUSTED
          and getattr(error, "details", lambda: None)() == error_messages.RPC_CAPACITY_LIMIT)


def tool_failure(method: str, error: grpc.RpcError | SubmissionUncertainError) -> dict[str, str | bool]:
    """Return sanitized tool evidence, retaining uncertain Message submission.

    Only known admission/validation rejections establish non-acceptance. An
    unrecognized failure after Submit may have lost its acceptance reply. Exact
    bounded-response diagnostics identify oversized reads; capacity alone does
    not. Provider context/subscription admission stays in each host adapter.

    Args:
        method: The existing Node RPC name, not a provider tool name.
        error: Transport failure whose raw detail must never be returned.

    Returns:
        A small public error value, with submission uncertainty when applicable.
    """
    if isinstance(error, SubmissionUncertainError):
        return {"error": error_messages.COMM_UNCONFIRMED, "outcome_unknown": True}
    code = error.code()
    detail = getattr(error, "details", lambda: None)()
    submit = method == "SubmitMessage"
    declared = submit_outcome_unknown(error) if submit else None
    if code is grpc.StatusCode.ALREADY_EXISTS and declared is not True:
        return {"error": error_messages.MSG_UID_CONFLICT_RESP}
    oversized = code is grpc.StatusCode.RESOURCE_EXHAUSTED and detail in (
        error_messages.RESP_EXCEED_LIMIT, error_messages.HISTORY_RESP_EXCEED_LIMIT,
    )
    if oversized and method != "SubmitMessage":
        return {"error": error_messages.HISTORY_RESP_EXCEED_LIMIT}
    unknown = declared if declared is not None else submit and not definite_submit_rejection(error)
    return {"error": error_messages.COMM_UNCONFIRMED, "outcome_unknown": unknown}
