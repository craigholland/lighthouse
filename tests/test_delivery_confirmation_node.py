"""Verify host and Agent receipts through actual Node TLS, PostgreSQL, and Redis."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime
import os
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import grpc
from lighthouse.common.v1 import communication_pb2 as common
from lighthouse.node.messaging.v1 import messaging_pb2 as wire
from lighthouse.node.messaging.v1.messaging_pb2_grpc import OwnerCommunicationsServiceStub
from redis import Redis
from sqlalchemy import text

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.permissions.message import Message as Permission
from src.backend.domain.runtime_credential import RuntimeCredential
from src.backend.infrastructure.adapters.runtime_node_client import RuntimeNodeClient, node_channel
from src.backend.services.lighthouse_node.composition import NodeWorkers
from src.backend.services.lighthouse_node.grpc_api import grpc_listener
from src.backend.services.models.project_participation import ProjectRoleCreate, RoleAssignmentCreate, RoleAssignmentReplace
from src.backend.services.models.registry import AgentRegistration, LocalInstallationCreate, RuntimeRegistration
from src.backend.services.project_participation_service import ProjectParticipationService
from src.backend.services.registry_service import RegistryService
from tests.postgres_fixtures import PostgresTestCase
from tests.test_registry_enrollment_pg import _certificate


class DeliveryConfirmationNodeTests(PostgresTestCase):
    """Own an isolated database, Redis namespace, and ephemeral TLS listener."""

    def test_host_and_agent_authority_remain_distinct_with_historical_attribution(self):
        """Use real collected attempts and reauthentication, and verify retained rows."""
        redis_url = os.getenv("LIGHTHOUSE_TEST_REDIS_URL")
        if not redis_url:
            self.skipTest("Set LIGHTHOUSE_TEST_REDIS_URL to disposable Redis")
        redis = Redis.from_url(redis_url, socket_timeout=2, socket_connect_timeout=2)
        self.addCleanup(redis.close)

        project, account, owner = uuid4(), self.owner(), OwnerAuthority()
        with self.connection() as connection:
            connection.execute(text("""
                INSERT INTO projects (uid, repo_account_uid, github_repository_id, github_repository, name, description)
                VALUES (:project, :account, 20, 'fixture/repo', 'Receipt fixture', '')
            """), {"project": project, "account": account.uid})

        scope = self.resources
        registry = RegistryService(scope.registry, scope.transactions, scope.audit)
        registry.initialize_local_installation(LocalInstallationCreate(machine_name="Fixture"), owner=owner)
        agent_uid = registry.register_agent(AgentRegistration(name="Fixture"), owner=owner).agents[0].uid
        roles = ProjectParticipationService(scope.participation, scope.transactions, scope.audit)

        def enroll(name, permissions):
            """Register a Runtime and install only its fixture public key."""
            view = registry.register_runtime(RuntimeRegistration(agent_uid=agent_uid, name=name, integration_key="codex"),
                                             owner=owner)
            runtime = next(item for item in view.runtimes if item.name == name)
            key = Ed25519PrivateKey.generate()
            credential = RuntimeCredential(uuid4(), runtime.uid,
                key.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo), datetime.now(UTC))
            with scope.transactions.transaction():
                scope.registry.add_credential(credential)
                scope.registry.save_runtime(replace(runtime, credential_ref=credential.uid))
            role = roles.create_role(ProjectRoleCreate(project_uid=project, name=name, permissions=permissions), owner=owner)
            assignment = roles.assign(RoleAssignmentCreate(project_role_uid=role.uid, runtime_uid=runtime.uid), owner=owner)
            return runtime.uid, key, credential, role.uid, assignment.uid

        limited = enroll("Limited", {Permission.read, Permission.send})
        ordinary = enroll("Ordinary", {Permission.read, Permission.send, Permission.acknowledge})
        workers = NodeWorkers.discover(self.database, redis)
        workers.reconcile_startup()
        workers.set_interfaces_ready(True)

        cert, key = _certificate()
        owner_token = uuid4().hex
        with grpc_listener(workers, "127.0.0.1:0", certificate=cert, key=key, token=owner_token.encode()) as port:
            async def exercise():
                """Drive the production Runtime and Owner RPCs without an Agent host."""
                async with node_channel(f"localhost:{port}", cert) as channel:
                    client = RuntimeNodeClient(channel)
                    owner_stub = OwnerCommunicationsServiceStub(channel)
                    md = (("authorization", f"Bearer {owner_token}"),)
                    token = await client.authenticate(str(limited[0]), limited[1])
                    other = await client.authenticate(str(ordinary[0]), ordinary[1])

                    async def send(role_uid, label):
                        request = wire.PrepareOwnerMessageRequest(draft=common.MessageDraft(
                            project_uid=str(project), recipient=common.Participant(project_role_uid=str(role_uid)),
                            content=label,
                        ))
                        prepared = await owner_stub.PrepareOwnerMessage(request, timeout=4, metadata=md)
                        await owner_stub.SubmitOwnerMessage(wire.SubmitOwnerMessageRequest(message=prepared.message),
                                                            timeout=4, metadata=md)
                        return prepared.message.uid

                    async def refuse(code, method, request, bearer):
                        with self.assertRaises(grpc.aio.AioRpcError) as failure:
                            await client.call(method, request, bearer)
                        self.assertEqual(failure.exception.code(), code)

                    async def entries():
                        response = await owner_stub.GetOwnerConversation(
                            wire.GetOwnerConversationRequest(project_uid=str(project)), timeout=4, metadata=md,
                        )
                        return {row.envelope.message.uid: row for row in response.entries}

                    uid = await send(limited[3], "Accepted host input")
                    offer = await client.take_next(token)
                    self.assertEqual(offer.message.uid, uid)
                    receipt = wire.ConfirmDeliveryRequest(message_uid=uid, correlation_uid=offer.correlation_uid)
                    read = wire.AcknowledgeRequest(message_uid=uid, correlation_uid=offer.correlation_uid,
                                                    milestone=common.RECEIPT_MILESTONE_READ)
                    legacy = wire.AcknowledgeRequest(message_uid=uid, correlation_uid=offer.correlation_uid,
                                                      milestone=common.RECEIPT_MILESTONE_DELIVERED)
                    await refuse(grpc.StatusCode.PERMISSION_DENIED, "Acknowledge", read, token)
                    await refuse(grpc.StatusCode.PERMISSION_DENIED, "Acknowledge", legacy, token)
                    await refuse(grpc.StatusCode.PERMISSION_DENIED, "ConfirmDelivery", receipt, other)
                    bad = wire.ConfirmDeliveryRequest(message_uid=uid, correlation_uid=str(uuid4()))
                    await refuse(grpc.StatusCode.PERMISSION_DENIED, "ConfirmDelivery", bad, token)
                    before = (await entries())[uid]
                    self.assertEqual(before.envelope.status, common.MESSAGE_STATUS_PENDING)
                    self.assertTrue(await client.confirm_delivery(uid, offer.correlation_uid, token))
                    delivered = (await entries())[uid]
                    self.assertEqual(delivered.envelope.status, common.MESSAGE_STATUS_DELIVERED)
                    self.assertFalse(delivered.envelope.HasField("read_datetime"))
                    self.assertEqual(delivered.attempts, before.attempts)

                    historical_uid = await send(limited[3], "Historical input")
                    historical = await client.take_next(token)
                    self.assertEqual(historical.message.uid, historical_uid)
                    ordinary_uid = await send(ordinary[3], "Read before host confirmation")
                    ordinary_offer = await client.take_next(other)
                    self.assertEqual(ordinary_offer.message.uid, ordinary_uid)
                    await client.call("Acknowledge", wire.AcknowledgeRequest(
                        message_uid=ordinary_uid, correlation_uid=ordinary_offer.correlation_uid,
                        milestone=common.RECEIPT_MILESTONE_READ,
                    ), other)
                    already_read = (await entries())[ordinary_uid]
                    self.assertTrue(await client.confirm_delivery(ordinary_uid, ordinary_offer.correlation_uid, other))
                    self.assertEqual((await entries())[ordinary_uid], already_read)

                    roles.release(ordinary[4], owner=owner)
                    roles.replace_assignment(RoleAssignmentReplace(project_role_uid=limited[3], runtime_uid=ordinary[0],
                                                                   expected_assignment_uid=limited[4]), owner=owner)
                    hist_request = wire.ConfirmDeliveryRequest(message_uid=historical_uid,
                                                               correlation_uid=historical.correlation_uid)
                    await refuse(grpc.StatusCode.PERMISSION_DENIED, "ConfirmDelivery", hist_request, other)
                    fresh = await client.authenticate(str(limited[0]), limited[1])
                    self.assertNotEqual(fresh, token)
                    await refuse(grpc.StatusCode.UNAUTHENTICATED, "ConfirmDelivery", hist_request, token)
                    self.assertIsNone(await client.take_next(fresh))
                    current = await client.call("ConfirmDelivery", hist_request, fresh)
                    self.assertEqual(current.envelope.status, common.MESSAGE_STATUS_DELIVERED)
                    stored = (await entries())[historical_uid]
                    self.assertEqual(len(stored.attempts), 1)
                    self.assertEqual(stored.attempts[0].runtime_uid, str(limited[0]))
                    self.assertEqual(stored.attempts[0].role_assignment_uid, str(limited[4]))
                    self.assertEqual(stored.attempts[0].correlation_uid, historical.correlation_uid)
                    with scope.transactions.transaction():
                        scope.registry.save_credential(replace(limited[2], revoked_datetime=datetime.now(UTC)))
                    await refuse(grpc.StatusCode.UNAUTHENTICATED, "ConfirmDelivery", hist_request, fresh)
                    self.assertEqual((await entries())[historical_uid], stored)

            asyncio.run(exercise())
