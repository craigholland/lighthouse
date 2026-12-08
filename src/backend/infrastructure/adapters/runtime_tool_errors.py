"""Translate Node RPC failures consistently for the three Runtime tool adapters."""

import grpc

from src.backend.domain.errors import messages as error_messages


def tool_failure(method: str, error: grpc.RpcError) -> dict[str, str | bool]:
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
    code = error.code()
    detail = getattr(error, "details", lambda: None)()
    metadata = getattr(error, "trailing_metadata", lambda: ())() or ()
    uncertain = method == "SubmitMessage" and any(
        key == "lighthouse-outcome-unknown" and value == "true" for key, value in metadata
    )
    if code is grpc.StatusCode.ALREADY_EXISTS and not uncertain:
        return {"error": error_messages.MSG_UID_CONFLICT_RESP}
    oversized = code is grpc.StatusCode.RESOURCE_EXHAUSTED and detail in (
        error_messages.RESP_EXCEED_LIMIT, error_messages.HISTORY_RESP_EXCEED_LIMIT,
    )
    if oversized and method != "SubmitMessage":
        return {"error": error_messages.HISTORY_RESP_EXCEED_LIMIT}
    rejected = code in (
        grpc.StatusCode.INVALID_ARGUMENT, grpc.StatusCode.PERMISSION_DENIED,
        grpc.StatusCode.UNAUTHENTICATED, grpc.StatusCode.NOT_FOUND,
    ) or (code is grpc.StatusCode.RESOURCE_EXHAUSTED and detail == error_messages.RPC_CAPACITY_LIMIT)
    return {"error": error_messages.COMM_UNCONFIRMED,
            "outcome_unknown": uncertain or (method == "SubmitMessage" and not rejected)}
