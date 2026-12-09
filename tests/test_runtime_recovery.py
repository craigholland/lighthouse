"""Exercise only the admitted native retry operations and transaction evidence."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

import grpc
from lighthouse.common.v1 import communication_pb2 as common
from lighthouse.node.messaging.v1 import messaging_pb2 as messages
from sqlalchemy.exc import DBAPIError

from src.backend.domain.errors.messaging import DeliveryUnavailableError, SubmissionUncertainError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.adapters.runtime_node_client import RuntimeNodeClient
from src.backend.infrastructure.adapters.runtime_tool_errors import tool_failure
from src.backend.infrastructure.database.sqlalchemy.transaction import SessionTransactions


def _failure(code, outcome=None):
    """Construct an error with the actual public trailing metadata shape."""
    trailing = () if outcome is None else (("lighthouse-outcome-unknown", outcome),)
    return grpc.aio.AioRpcError(code, (), trailing)


class NativeRecoveryTests(unittest.IsolatedAsyncioTestCase):
    """Keep exact request identity, cancellation and operation boundaries visible."""

    async def test_submit_uncertainty_survives_later_definite_rollback(self):
        client = RuntimeNodeClient(Mock())
        first = _failure(grpc.StatusCode.UNAVAILABLE)
        second = _failure(grpc.StatusCode.UNAVAILABLE, "false")
        rpc = client._messages.SubmitMessage = AsyncMock(side_effect=[first, second, second])
        request = messages.SubmitMessageRequest()
        with self.assertRaises(SubmissionUncertainError) as result:
            await client.call("SubmitMessage", request, "synthetic")
        self.assertTrue(tool_failure("SubmitMessage", result.exception)["outcome_unknown"])
        self.assertFalse(tool_failure("SubmitMessage", second)["outcome_unknown"])
        self.assertEqual(rpc.await_count, 3)
        self.assertTrue(all(call.args[0] is request for call in rpc.await_args_list))

    async def test_lost_claim_never_retries_and_cancellation_does_not_restart_submit(self):
        client = RuntimeNodeClient(Mock())
        claim = client._messages.TakeNext = AsyncMock(side_effect=_failure(grpc.StatusCode.UNAVAILABLE))
        with self.assertRaises(DeliveryUnavailableError):
            await client.take_next("synthetic")
        claim.assert_awaited_once()

        dispatched = asyncio.Event()

        async def lost(*args, **kwargs):
            dispatched.set()
            raise _failure(grpc.StatusCode.UNAVAILABLE)

        submit = client._messages.SubmitMessage = AsyncMock(side_effect=lost)
        task = asyncio.create_task(client.call("SubmitMessage", messages.SubmitMessageRequest(), "synthetic"))
        await dispatched.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        submit.assert_awaited_once()

    async def test_claim_requires_explicit_rollback_and_keeps_exact_session(self):
        client = RuntimeNodeClient(Mock())
        marker = ("lighthouse-claim-rolled-back", "true")
        unavailable = grpc.StatusCode.UNAVAILABLE
        rolled_back = grpc.aio.AioRpcError(unavailable, (), (marker,))
        response = messages.TakeNextResponse()
        claim = client._messages.TakeNext = AsyncMock(side_effect=[rolled_back, rolled_back, response])
        self.assertIsNone(await client.take_next("original", host_context_ref="retained", idempotent_acceptance=True))
        self.assertEqual(claim.await_count, 3)
        first = claim.await_args_list[0]
        for call in claim.await_args_list:
            self.assertIs(call.args[0], first.args[0])
            self.assertEqual(call.kwargs["metadata"], (("authorization", "Bearer original"),))
        self.assertEqual((first.args[0].host_context_ref, first.args[0].idempotent_acceptance), ("retained", True))

        for code, trailers in ((unavailable, ()), (unavailable, (marker, (marker[0], "false"))),
                               (unavailable, ((marker[0], "unknown"),)), (unavailable, (("lighthouse-outcome-unknown", "false"),)),
                               (grpc.StatusCode.DEADLINE_EXCEEDED, (marker,))):
            with self.subTest(code=code, trailers=trailers):
                claim = client._messages.TakeNext = AsyncMock(side_effect=grpc.aio.AioRpcError(code, (), trailers))
                with self.assertRaises(DeliveryUnavailableError):
                    await client.take_next("original")
                claim.assert_awaited_once()
        claim = client._messages.TakeNext = AsyncMock(side_effect=rolled_back)
        with self.assertRaises(DeliveryUnavailableError):
            await client.take_next("original")
        self.assertEqual(claim.await_count, 3)

    async def test_confirmation_retries_exact_receipt_but_not_authority_refusal(self):
        client = RuntimeNodeClient(Mock())
        error = _failure(grpc.StatusCode.DEADLINE_EXCEEDED)
        reply = messages.ConfirmDeliveryResponse(envelope=common.Envelope(
            message=common.Message(uid="message"), status=common.MESSAGE_STATUS_READ,
        ))
        confirm = client._messages.ConfirmDelivery = AsyncMock(side_effect=[error, reply])
        self.assertTrue(await client.confirm_delivery("message", "correlation", "original"))
        first, second = confirm.await_args_list
        self.assertEqual(first.args[0], messages.ConfirmDeliveryRequest(message_uid="message", correlation_uid="correlation"))
        self.assertIs(first.args[0], second.args[0])
        self.assertEqual(first.kwargs["metadata"], second.kwargs["metadata"])
        confirm = client._messages.ConfirmDelivery = AsyncMock(side_effect=_failure(grpc.StatusCode.PERMISSION_DENIED))
        self.assertFalse(await client.confirm_delivery("message", "correlation", "original"))
        confirm.assert_awaited_once()

    async def test_submit_rollback_retries_exactly_and_only_matching_envelope_resolves(self):
        client = RuntimeNodeClient(Mock())
        request = messages.SubmitMessageRequest(message=common.Message(uid="message", content="unchanged"))
        envelope = common.Envelope(message=request.message, status=common.MESSAGE_STATUS_PENDING)
        envelope.accepted_datetime.FromJsonString("2026-12-09T00:00:00Z")
        reply = messages.SubmitMessageResponse(envelope=envelope)
        rollback = _failure(grpc.StatusCode.UNAVAILABLE, "false")
        lost = _failure(grpc.StatusCode.UNAVAILABLE)
        for first in (rollback, lost):
            rpc = client._messages.SubmitMessage = AsyncMock(side_effect=[first, reply])
            self.assertEqual(await client.call("SubmitMessage", request, "original"), reply)
            self.assertEqual(rpc.await_count, 2)
            self.assertTrue(all(call.args[0] is request for call in rpc.await_args_list))

        unmatched = messages.SubmitMessageResponse(envelope=envelope)
        unmatched.envelope.message.content = "changed"
        missing_time = messages.SubmitMessageResponse(envelope=envelope)
        missing_time.envelope.ClearField("accepted_datetime")
        unknown_status = messages.SubmitMessageResponse(envelope=envelope)
        unknown_status.envelope.status = 99
        for bad in (messages.SubmitMessageResponse(), unmatched, missing_time, unknown_status):
            rpc = client._messages.SubmitMessage = AsyncMock(side_effect=[lost, bad])
            with self.assertRaises(SubmissionUncertainError):
                await client.call("SubmitMessage", request, "original")
            self.assertEqual(rpc.await_count, 2)

    async def test_received_cancelled_keeps_prior_uncertainty_without_retry(self):
        client = RuntimeNodeClient(Mock())
        submit = client._messages.SubmitMessage = AsyncMock(side_effect=[
            _failure(grpc.StatusCode.UNAVAILABLE), _failure(grpc.StatusCode.CANCELLED, "false"),
        ])
        with self.assertRaises(SubmissionUncertainError):
            await client.call("SubmitMessage", messages.SubmitMessageRequest(), "original")
        self.assertEqual(submit.await_count, 2)

    async def test_read_retries_only_transient_failures(self):
        client = RuntimeNodeClient(Mock())
        reply = messages.GetSentStatusResponse()
        status = client._messages.GetSentStatus = AsyncMock(side_effect=[_failure(grpc.StatusCode.DEADLINE_EXCEEDED), reply])
        self.assertIs(await client.call("GetSentStatus", messages.GetSentStatusRequest(), "synthetic"), reply)
        self.assertEqual(status.await_count, 2)
        denied = client._messages.GetSentStatus = AsyncMock(side_effect=_failure(grpc.StatusCode.UNAUTHENTICATED))
        with self.assertRaises(grpc.aio.AioRpcError):
            await client.call("GetSentStatus", messages.GetSentStatusRequest(), "synthetic")
        denied.assert_awaited_once()


class TransactionRecoveryTests(unittest.TestCase):
    """Only recognized application failures with successful cleanup stay local."""

    def test_sqlstate_is_not_enough_to_exempt_reconciliation(self):
        driver = type("DriverFailure", (Exception,), {"sqlstate": "55P03"})()
        statement = DBAPIError(None, None, driver)
        invalidated = DBAPIError(None, None, driver, connection_invalidated=True)
        for stage in ("statement", "rollback", "close", "commit", "begin", "setup", "invalidated"):
            with self.subTest(stage=stage):
                session = Mock()
                session.in_transaction.return_value = False
                names = {"begin": "begin", "setup": "execute", "commit": "commit",
                         "rollback": "rollback", "close": "close"}
                if stage in names:
                    getattr(session, names[stage]).side_effect = statement
                with self.assertRaises(PersistenceError) as result:
                    with SessionTransactions(session).transaction(read_only=stage == "setup"):
                        if stage in {"statement", "rollback", "close", "invalidated"}:
                            raise invalidated if stage == "invalidated" else statement
                self.assertEqual(result.exception.requires_reconciliation, stage != "statement")
                self.assertEqual(result.exception.outcome_unknown, stage in {"close", "commit"})
                session.close.assert_called_once()
