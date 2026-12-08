"""Exercise only the admitted native retry operations and transaction evidence."""

import asyncio
import unittest
from unittest.mock import AsyncMock, Mock

import grpc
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
        rpc = client._messages.SubmitMessage = AsyncMock(side_effect=[first, second])
        request = messages.SubmitMessageRequest()
        with self.assertRaises(SubmissionUncertainError) as result:
            await client.call("SubmitMessage", request, "synthetic")
        self.assertTrue(tool_failure("SubmitMessage", result.exception)["outcome_unknown"])
        self.assertFalse(tool_failure("SubmitMessage", second)["outcome_unknown"])
        self.assertEqual(rpc.await_count, 2)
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
