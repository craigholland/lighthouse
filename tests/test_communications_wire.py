"""Check finite history and credential isolation over two verified TLS gRPC hops."""

from datetime import UTC, datetime
from types import SimpleNamespace
import unittest
from uuid import uuid4

import grpc
from lighthouse.backend.communications.v1 import communications_pb2 as owner
from lighthouse.backend.communications.v1.communications_pb2_grpc import CommunicationsServiceStub

from src.backend.domain.communication import JournalEntry
from src.backend.domain.message import Envelope, Message, MessageStatus, Participant, ParticipantKind
from src.backend.services.api.communication_wire import CLIENT_SIZES
from src.backend.services.api.native_communications import NodeOwnerClient
from src.backend.services.api.native_grpc import enrollment_server
from src.backend.services.lighthouse_node.grpc_api import grpc_listener
from tests.test_registry_enrollment_pg import _certificate


class _LargeHistory:
    """Supply deterministic source history without claiming actual PG evidence."""

    def __init__(self):
        """Populate legitimate maximum-text Messages with recognizable ordering."""
        self.project_uid, role_uid = uuid4(), uuid4()
        when = datetime(2026, 12, 6, 21, tzinfo=UTC)
        self.entries = tuple(JournalEntry(Envelope(
            Message(uuid4(), self.project_uid, Participant(ParticipantKind.OWNER),
                    Participant(ParticipantKind.PROJECT_ROLE, role_uid), "🌕" * 16384, when),
            MessageStatus.PENDING, when,
        )) for _ in range(100))

    def owner_history(self, project_uid, *, owner, limit):
        """Return complete history for the configured Owner and Project."""
        assert project_uid == self.project_uid and owner.actor == "Owner"
        return self.entries[-limit:]

    def communications_call(self, operation):
        """Stand in only for the worker-local history source."""
        return operation(SimpleNamespace(conversation=self))


class HistoryTransportTests(unittest.TestCase):
    """Show valid history crosses both TLS message boundaries without truncation."""

    def test_large_history_and_sanitized_oversize(self):
        certificate, key = _certificate()
        tls = grpc.ssl_channel_credentials(root_certificates=certificate)
        node_token = b"synthetic-node-token-for-wire-test-only"
        owner_token = b"synthetic-owner-token-for-wire-test-only"
        history = _LargeHistory()
        with grpc_listener(history, "127.0.0.1:0", certificate=certificate, key=key, token=node_token) as node_port:
            with grpc.secure_channel(f"localhost:{node_port}", tls, options=CLIENT_SIZES) as node_channel:
                node = NodeOwnerClient(node_channel, node_token.decode("ascii"))
                with enrollment_server(None, "127.0.0.1:0", certificate=certificate, private_key=key,
                                       token=owner_token, node_owner=node) as backend_port:
                    with grpc.secure_channel(f"localhost:{backend_port}", tls, options=CLIENT_SIZES) as channel:
                        client = CommunicationsServiceStub(channel)
                        request = owner.GetConversationRequest(project_uid=str(history.project_uid), limit=100)
                        metadata = (("authorization", "Bearer " + owner_token.decode("ascii")),)
                        with self.assertRaises(grpc.RpcError) as rejected:
                            client.GetConversation(request, metadata=(("authorization", "Bearer " + node_token.decode()),), timeout=5)
                        self.assertEqual(rejected.exception.code(), grpc.StatusCode.UNAUTHENTICATED)
                        result = client.GetConversation(request, metadata=metadata, timeout=10)
                        self.assertGreater(result.ByteSize(), 4 * 1024 * 1024)
                        self.assertEqual([entry.envelope.message.uid for entry in result.entries],
                                         [str(entry.envelope.message.uid) for entry in history.entries])
                        self.assertTrue(all(len(entry.envelope.message.content) == 16384 for entry in result.entries))
                        retained = history.entries[-1]
                        history.entries = (*history.entries[:-1], JournalEntry(retained.envelope, diagnostic="x" * (16 * 1024 * 1024)))
                        with self.assertRaises(grpc.RpcError) as oversize:
                            client.GetConversation(request, metadata=metadata, timeout=10)
                        self.assertEqual(oversize.exception.code(), grpc.StatusCode.RESOURCE_EXHAUSTED)
                        self.assertIn("request fewer", oversize.exception.details().lower())
