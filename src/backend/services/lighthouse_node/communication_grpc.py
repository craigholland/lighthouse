"""Expose the Node's role and protected Owner communications RPCs."""

from collections.abc import Callable
from secrets import compare_digest
from time import monotonic

from lighthouse.common.v1 import communication_pb2 as common

import grpc
from lighthouse.node.messaging.v1 import messaging_pb2 as wire
from lighthouse.node.messaging.v1 import messaging_pb2_grpc as rpc

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import HandoffOutcome, ReceiptMilestone
from src.backend.domain.errors.messaging import (
    CommunicationDeniedError, CommunicationNotFoundError, ConversationResetRequiredError, MessageConflictError,
)
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.domain.errors.runtime_participation import RuntimeAccessDeniedError
from src.backend.services.api.communication_wire import (
    identity, read_draft, read_message, write_entry, write_envelope, write_message, write_offer, write_role,
)
from src.backend.services.models.communications import HandoffReport, MAX_RESPONSE_BYTES, ReceiptInput


def _bearer(context) -> str:
    """Read exactly one Runtime or service token, never a request authority flag."""
    values = [value for key, value in context.invocation_metadata() if key == "authorization"]
    if len(values) != 1 or not values[0].startswith("Bearer "):
        context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.COMM_AUTHORITY_REQUIRED)
    token = values[0][7:]
    if not 1 <= len(token) <= 256 or not token.isascii() or any(char.isspace() for char in token):
        context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.COMM_AUTHORITY_REQUIRED)
    return token


def _result(context, operation: Callable, *, runtime_method: str = ""):
    """Return bounded replies and translate failures without disclosing inputs."""
    try:
        response = operation()
    except MessageConflictError:
        context.abort(grpc.StatusCode.ALREADY_EXISTS, error_messages.MSG_UID_CONFLICT_RESP)
    except CommunicationDeniedError:
        context.abort(grpc.StatusCode.PERMISSION_DENIED, error_messages.PARTICIPATION_DENIED)
    except CommunicationNotFoundError:
        context.abort(grpc.StatusCode.NOT_FOUND, error_messages.COMM_NOT_FOUND)
    except RuntimeAccessDeniedError:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.RUNTIME_AUTHORITY_UNCONFIRMED)
    except PersistenceError as error:
        if not error.requires_reconciliation and not error.outcome_unknown:
            if runtime_method == "TakeNext":
                context.set_trailing_metadata((("lighthouse-claim-rolled-back", "true"),))
            elif runtime_method == "SubmitMessage":
                context.set_trailing_metadata((("lighthouse-outcome-unknown", "false"),))
        context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.COMM_OUTCOME_UNCONFIRMED)
    except NodeUnavailableError:
        context.abort(grpc.StatusCode.UNAVAILABLE, error_messages.COMM_OUTCOME_UNCONFIRMED)
    except ConversationResetRequiredError:
        context.abort(grpc.StatusCode.FAILED_PRECONDITION, error_messages.CONV_VIEW_RESET_REQUIRED)
    except ValueError:
        context.abort(grpc.StatusCode.INVALID_ARGUMENT, error_messages.COMM_REQ_INVALID)
    if response.ByteSize() > MAX_RESPONSE_BYTES:
        context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, error_messages.HISTORY_RESP_EXCEED_LIMIT)
    return response


def runtime_operation(graph, method: str, request, token: str):
    """Translate one Runtime operation shared by gRPC and the official MCP SDK."""
    match method:
        case "PrepareMessage":
            return wire.PrepareMessageResponse(message=write_message(graph.messaging.prepare_message(read_draft(request.draft), token=token)))
        case "SubmitMessage":
            return wire.SubmitMessageResponse(envelope=write_envelope(graph.messaging.submit_message(read_message(request.message), token=token)))
        case "TakeNext":
            # TODO(post-MVP): The private, good-faith MVP deliberately trusts
            # these integration declarations. Authentication identifies the
            # Runtime; it does not prove provider idempotency or retained-context
            # continuity. Revisit capability evidence and context binding when
            # hardening this boundary for production.
            ref = request.host_context_ref
            if len(ref) > 256 or not ref.isascii() or (ref and not ref.isprintable()):
                raise ValueError(error_messages.HOST_CONTEXT_REF_INVALID)
            offer = graph.delivery.take_next(token=token, idempotent_acceptance=request.idempotent_acceptance,
                                              host_context_ref=ref)
            return wire.TakeNextResponse() if offer is None else wire.TakeNextResponse(offer=write_offer(offer))
        case "ReportOutcome":
            outcomes = (HandoffOutcome.UNCERTAIN, HandoffOutcome.NOT_ACCEPTED, HandoffOutcome.PERMANENT_FAILURE)
            if not request.HasField("outcome") or request.outcome not in range(len(outcomes)):
                raise ValueError(error_messages.HANDOFF_OUTCOME_REQUIRED)
            value = graph.delivery.report_outcome(HandoffReport(
                message_uid=identity(request.message_uid), correlation_uid=identity(request.correlation_uid),
                offer_count=request.offer_count, outcome=outcomes[request.outcome],
            ), token=token)
            return wire.ReportOutcomeResponse(envelope=write_envelope(value))
        case "Acknowledge":
            if not request.HasField("milestone") or request.milestone not in (0, 1):
                raise ValueError(error_messages.RECEIPT_MILESTONE_REQUIRED)
            milestone = ReceiptMilestone.READ if request.milestone == 1 else ReceiptMilestone.DELIVERED
            value = graph.messaging.acknowledge(ReceiptInput(
                message_uid=identity(request.message_uid), correlation_uid=identity(request.correlation_uid), milestone=milestone,
            ), token=token)
            return wire.AcknowledgeResponse(envelope=write_envelope(value))
        case "GetConversation":
            value = graph.conversation.runtime_history(identity(request.project_uid), token=token, limit=request.limit or 50)
            return wire.GetConversationResponse(messages=[write_envelope(item) for item in value.messages])
        case "GetChanges":
            value = graph.conversation.runtime_changes(identity(request.project_uid), token=token,
                                                        cursor=request.cursor, limit=request.limit or 50)
            return wire.GetChangesResponse(project_uid=str(value.project_uid),
                messages=[write_envelope(item) for item in value.messages],
                next_cursor=value.next_cursor, has_more=value.has_more)
        case "GetSentStatus":
            value = graph.conversation.sent_status(identity(request.message_uid), token=token)
            return wire.GetSentStatusResponse(envelope=write_envelope(value))
        case "GetProjectContext":
            value = graph.conversation.project_context(identity(request.project_uid), token=token)
            return wire.GetProjectContextResponse(
                project_uid=str(value.project_uid), own_role_uid=str(value.own_role_uid),
                roles=[write_role(role) for role in value.roles],
            )
        case _:
            raise ValueError(error_messages.RUNTIME_OP_UNSUPPORTED)


class RuntimeCommunicationsRPC(rpc.RuntimeMessagingServiceServicer):
    """Translate only current Runtime messages and role-safe views."""

    def __init__(self, workers) -> None:
        """Retain a worker factory, never a SQLAlchemy Session."""
        self._workers = workers

    def _call(self, context, method, request):
        """Authenticate the caller and translate the shared operation outcome."""
        token = _bearer(context)
        return _result(context, lambda: self._workers.communications_call(
            lambda graph: runtime_operation(graph, method, request, token),
        ), runtime_method=method)

    def PrepareMessage(self, request, context):
        """Prepare without a durable acceptance write."""
        return self._call(context, "PrepareMessage", request)

    def SubmitMessage(self, request, context):
        """Return positive submission only after confirmed commit."""
        return self._call(context, "SubmitMessage", request)

    def TakeNext(self, request, context):
        """Return a durable claimed offer or no eligible work."""
        return self._call(context, "TakeNext", request)

    def ReportOutcome(self, request, context):
        """Report an exact authenticated negative or uncertain offer result."""
        return self._call(context, "ReportOutcome", request)

    def ConfirmDelivery(self, request, context):
        """Record native host acceptance without exposing a tool or milestone choice."""
        token = _bearer(context)
        return _result(context, lambda: self._workers.communications_call(
            lambda graph: wire.ConfirmDeliveryResponse(envelope=write_envelope(
                graph.messaging.confirm_delivery(
                    identity(request.message_uid), identity(request.correlation_uid), token=token,
                ),
            )),
        ))

    def Acknowledge(self, request, context):
        """Record explicit evidence using the original attempt."""
        return self._call(context, "Acknowledge", request)

    def GetConversation(self, request, context):
        """Return only current-role history."""
        return self._call(context, "GetConversation", request)

    def GetChanges(self, request, context):
        """Return bounded replay within this Runtime's freshly authorized role."""
        return self._call(context, "GetChanges", request)

    def GetSentStatus(self, request, context):
        """Return status for a Message sent by the current role."""
        return self._call(context, "GetSentStatus", request)

    def GetProjectContext(self, request, context):
        """Expose role definitions, not other Runtime identities."""
        return self._call(context, "GetProjectContext", request)


class OwnerCommunicationsRPC(rpc.OwnerCommunicationsServiceServicer):
    """Require the independent Backend service credential for Owner authority."""

    def __init__(self, workers, service_token: bytes) -> None:
        """Retain protected service authority without accepting Runtime tokens."""
        self._workers = workers
        self._service_token = service_token

    def _owner(self, context) -> OwnerAuthority:
        """Construct Owner only after Backend service authentication."""
        if not compare_digest(_bearer(context).encode("ascii"), self._service_token):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, error_messages.BACKEND_AUTHORITY_REQUIRED)
        return OwnerAuthority()

    def PrepareOwnerMessage(self, request, context):
        """Prepare a stable Owner draft through the shared MessagingService."""
        owner = self._owner(context)
        return _result(context, lambda: self._workers.communications_call(lambda graph: wire.PrepareOwnerMessageResponse(
            message=write_message(graph.messaging.prepare_message(read_draft(request.draft), owner=owner)),
        )))

    def SubmitOwnerMessage(self, request, context):
        """Return a positively committed Owner submission or a safe failure."""
        owner = self._owner(context)
        return _result(context, lambda: self._workers.communications_call(lambda graph: wire.SubmitOwnerMessageResponse(
            envelope=write_envelope(graph.messaging.submit_message(read_message(request.message), owner=owner)),
        )))

    def GetOwnerConversation(self, request, context):
        """Return complete bounded Owner history, including all attribution."""
        owner = self._owner(context)
        return _result(context, lambda: self._workers.communications_call(lambda graph: wire.GetOwnerConversationResponse(
            entries=[write_entry(item) for item in graph.conversation.owner_history(
                identity(request.project_uid), owner=owner, limit=request.limit or 50,
            )],
        )))

    def _changes(self, request, cursor, context, owner):
        """Read an authorized page in a fresh repository scope and size-check it."""
        def read(graph):
            """Project only attributed Owner entries, never Session secrets."""
            value = graph.conversation.owner_changes(identity(request.project_uid), owner=owner,
                                                      cursor=cursor, limit=request.limit or 50)
            return common.OwnerConversationChanges(project_uid=str(value.project_uid),
                entries=[write_entry(item) for item in value.entries],
                next_cursor=value.next_cursor, has_more=value.has_more)

        return _result(context, lambda: self._workers.communications_call(read))

    def GetOwnerChanges(self, request, context):
        """Replay current retained records for the authenticated Backend."""
        owner = self._owner(context)
        response = wire.GetOwnerChangesResponse(page=self._changes(request, request.cursor, context, owner))
        return _result(context, lambda: response)

    def WatchOwnerChanges(self, request, context):
        """Poll with one bounded page and no held SQL while waiting for a hint."""
        owner = self._owner(context)
        cursor = request.cursor
        remaining = context.time_remaining()
        # Complete just before the upstream deadline so an idle watch can return
        # its final (possibly empty) cursor without an artificial timeout.
        finish = monotonic() + min(55, max(0, remaining - 0.25)) if remaining is not None else monotonic() + 55
        page = self._changes(request, cursor, context, owner)
        context.send_initial_metadata(())
        while context.is_active():
            final = monotonic() >= finish
            if page.entries or page.next_cursor != cursor or final:
                response = wire.WatchOwnerChangesResponse(page=page)
                yield _result(context, lambda: response)
                return
            left = finish - monotonic()
            if left > 0:
                self._workers.communications_call(lambda graph: graph.conversation.wait_for_changes(
                    identity(request.project_uid), timeout_seconds=min(1.0, left),
                ))
            if context.is_active():
                page = self._changes(request, cursor, context, owner)

    def MarkOwnerRead(self, request, context):
        """Record explicit Owner viewing of a retained Owner-addressed Message."""
        owner = self._owner(context)
        return _result(context, lambda: self._workers.communications_call(lambda graph: wire.MarkOwnerReadResponse(
            envelope=write_envelope(graph.messaging.owner_read(identity(request.message_uid), owner=owner)),
        )))

    def RequestOwnerRetry(self, request, context):
        """Record an explicit Owner retry request through the protected service."""
        owner = self._owner(context)
        def request_retry(graph):
            """Distinguish an authorized but unsafe retry from service authentication failure."""
            try:
                return wire.RequestOwnerRetryResponse(envelope=write_envelope(
                    graph.delivery.request_retry(identity(request.message_uid), owner=owner),
                ))
            except CommunicationDeniedError:
                context.abort(grpc.StatusCode.FAILED_PRECONDITION, error_messages.MSG_RETRY_INELIGIBLE)
        return _result(context, lambda: self._workers.communications_call(request_retry))
