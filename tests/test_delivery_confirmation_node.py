"""Verify host and Agent receipts through actual Node TLS, PostgreSQL, and Redis."""

import asyncio
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import UTC, datetime, timedelta
import os
from unittest.mock import Mock, patch
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
import grpc
from lighthouse.common.v1 import communication_pb2 as common
from lighthouse.node.messaging.v1 import messaging_pb2 as wire
from lighthouse.node.messaging.v1.messaging_pb2_grpc import OwnerCommunicationsServiceStub
from redis import Redis
from sqlalchemy import text

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.communication import HostReceipt, ReceiptMilestone
from src.backend.domain.errors.messaging import DeliveryUnavailableError, SubmissionUncertainError
from src.backend.domain.permissions.message import Message as Permission
from src.backend.domain.runtime_credential import RuntimeCredential
from src.backend.infrastructure.adapters.codex_runtime import _heartbeat
from src.backend.infrastructure.adapters.runtime_delivery import deliver_to_host
from src.backend.infrastructure.adapters.runtime_node_client import RuntimeNodeClient, node_channel
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.communication_wire import read_offer
from src.backend.services.lighthouse_node.composition import NodeWorkers
from src.backend.services.lighthouse_node.delivery_service import DeliveryService
from src.backend.services.lighthouse_node.grpc_api import grpc_listener
from src.backend.services.models.project_participation import ProjectRoleCreate, RoleAssignmentCreate, RoleAssignmentReplace
from src.backend.services.models.registry import AgentRegistration, LocalInstallationCreate, RuntimeRegistration
from src.backend.services.project_participation_service import ProjectParticipationService
from src.backend.services.registry_service import RegistryService
from tests.postgres_fixtures import PostgresTestCase
from tests.test_registry_enrollment_pg import _certificate


class DeliveryConfirmationNodeTests(PostgresTestCase):
    """Own an isolated database, Redis namespace, and ephemeral TLS listener."""

    @contextmanager
    def _node(self, *, separate_database=False):
        """Compose the existing TLS Node against this test's isolated stores."""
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
        database = self.database
        if separate_database:
            database = Database(self.url)
            self.addCleanup(database.dispose)
        workers = NodeWorkers.discover(database, redis)
        workers.reconcile_startup()
        workers.set_interfaces_ready(True)

        cert, key = _certificate()
        owner_token = uuid4().hex
        with grpc_listener(workers, "127.0.0.1:0", certificate=cert, key=key, token=owner_token.encode()) as port:
            yield workers, roles, limited, ordinary, project, owner, owner_token, cert, port

    def test_host_and_agent_authority_remain_distinct_with_historical_attribution(self):
        """Use real collected attempts and reauthentication, and verify retained rows."""
        with self._node() as (_, roles, limited, ordinary, project, owner, owner_token, cert, port):
            scope = self.resources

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
                    host = Mock()
                    host.accept.return_value = HostReceipt(UUID(uid), UUID(offer.correlation_uid), ReceiptMilestone.DELIVERED)
                    exact = deliver_to_host(read_offer(offer), host)
                    confirmations = []
                    committed = None
                    confirm_rpc = client._messages.ConfirmDelivery

                    async def drop_confirmation_reply(request, **kwargs):
                        nonlocal committed
                        confirmations.append(request.SerializeToString())
                        result = await confirm_rpc(request, **kwargs)
                        if len(confirmations) == 1:
                            committed = result.envelope
                            raise grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), ())
                        self.assertEqual(result.envelope, committed)
                        return result

                    client._messages.ConfirmDelivery = drop_confirmation_reply
                    self.assertTrue(await client.confirm_delivery(str(exact.message_uid), str(exact.correlation_uid), token))
                    client._messages.ConfirmDelivery = confirm_rpc
                    host.accept.assert_called_once()
                    self.assertEqual(confirmations, [receipt.SerializeToString()] * 2)
                    delivered = (await entries())[uid]
                    self.assertEqual(delivered.envelope, committed)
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

    def test_journal_delivery_survives_node_restart_without_streams(self):
        """Restart the Node graph and TLS listener on the same owned PostgreSQL/Redis."""
        redis_url = os.getenv("LIGHTHOUSE_TEST_REDIS_URL")
        if not redis_url:
            self.skipTest("Set LIGHTHOUSE_TEST_REDIS_URL to disposable Redis")
        now = datetime.now(UTC)

        def delivery(*args, **kwargs):
            return DeliveryService(*args, **kwargs, clock=lambda: now)

        def counts(redis):
            return {name: stats["calls"] for name, stats in redis.info("commandstats").items()
                    if name.startswith("cmdstat_x")}

        async def send(stub, metadata, project, role, content):
            prepared = await stub.PrepareOwnerMessage(wire.PrepareOwnerMessageRequest(
                draft=common.MessageDraft(project_uid=str(project), content=content,
                                          recipient=common.Participant(project_role_uid=str(role))),
            ), timeout=4, metadata=metadata)
            request = wire.SubmitOwnerMessageRequest(message=prepared.message)
            accepted = await stub.SubmitOwnerMessage(request, timeout=4, metadata=metadata)
            return request, accepted

        async def history(stub, metadata, project):
            reply = await stub.GetOwnerConversation(wire.GetOwnerConversationRequest(
                project_uid=str(project),
            ), timeout=4, metadata=metadata)
            return {entry.envelope.message.uid: entry for entry in reply.entries}

        with (Redis.from_url(redis_url, socket_timeout=2, socket_connect_timeout=2) as redis,
              patch("src.backend.services.lighthouse_node.composition.DeliveryService", side_effect=delivery)):
            initial_counts = counts(redis)
            with self._node() as (initial, roles, limited, ordinary, project, owner, owner_token, cert, port):
                orphan_role = roles.create_role(ProjectRoleCreate(
                    project_uid=project, name="Unoccupied", permissions={Permission.read},
                ), owner=owner)
                metadata = (("authorization", f"Bearer {owner_token}"),)

                async def before_restart():
                    nonlocal now
                    async with node_channel(f"localhost:{port}", cert) as channel:
                        client, stub = RuntimeNodeClient(channel), OwnerCommunicationsServiceStub(channel)
                        a = await client.authenticate(str(limited[0]), limited[1])
                        b = await client.authenticate(str(ordinary[0]), ordinary[1])
                        with redis.pubsub() as observer:
                            observer.subscribe(f"lighthouse:{initial.node_uid}:conversation:{project}")
                            self.assertEqual(observer.get_message(timeout=2)["type"], "subscribe")
                            request, accepted = await send(stub, metadata, project, limited[3], "Safe retry")
                            notification = observer.get_message(timeout=2)
                            self.assertEqual(notification["data"].decode("ascii"), str(project))
                        self.assertEqual(await stub.SubmitOwnerMessage(request, timeout=4, metadata=metadata),
                                         accepted)
                        safe_uid = request.message.uid
                        first = await client.take_next(a, idempotent_acceptance=True, host_context_ref="retained")
                        self.assertEqual((first.message.uid, first.offer_count), (safe_uid, 1))
                        for offer_count in (2, 3):
                            now += timedelta(seconds=120)
                            again = await client.take_next(a, idempotent_acceptance=True, host_context_ref="retained")
                            self.assertEqual((again.message.uid, again.correlation_uid, again.offer_count),
                                             (safe_uid, first.correlation_uid, offer_count))
                        now += timedelta(seconds=120)
                        self.assertIsNone(await client.take_next(a, idempotent_acceptance=True,
                                                                 host_context_ref="retained"))
                        await stub.RequestOwnerRetry(wire.RequestOwnerRetryRequest(message_uid=safe_uid),
                                                     timeout=4, metadata=metadata)
                        held, _ = await send(stub, metadata, project, ordinary[3], "Hold uncertain")
                        self.assertEqual((await client.take_next(b)).message.uid, held.message.uid)
                        orphan, _ = await send(stub, metadata, project, orphan_role.uid, "Unoccupied role")
                        one, _ = await send(stub, metadata, project, limited[3], "First pending")
                        two, _ = await send(stub, metadata, project, limited[3], "Second pending")
                        prior = await history(stub, metadata, project)
                        self.assertEqual(len(prior), 5)
                        self.assertTrue(prior[safe_uid].attempts[0].retry_requested)
                        self.assertFalse(prior[orphan.message.uid].attempts)
                        return a, b, first, held.message.uid, orphan.message.uid, (one.message.uid, two.message.uid), prior

                old_a, old_b, first, held_uid, orphan_uid, ordered, prior = asyncio.run(before_restart())
                self.assertEqual(counts(redis), initial_counts)
                # Stand in for a retained pre-upgrade key. Neither restart nor delivery may touch it.
                unused_key = f"lighthouse:{initial.node_uid}:message-hints"
                redis.xadd(unused_key, {"message_uid": orphan_uid})
                retained = redis.dump(unused_key)
                after_seed = counts(redis)

            restarted = NodeWorkers.discover(self.database, redis)
            self.assertEqual(restarted.node_uid, initial.node_uid)
            self.assertIsNot(restarted.process, initial.process)
            self.assertFalse(restarted.status().ready)
            restarted.reconcile_startup()
            restarted.set_interfaces_ready(True)
            self.assertTrue(restarted.status().ready)

            async def after_restart(new_cert, new_port):
                async with node_channel(f"localhost:{new_port}", new_cert) as channel:
                    client, stub = RuntimeNodeClient(channel), OwnerCommunicationsServiceStub(channel)
                    for old in (old_a, old_b):
                        with self.assertRaises(grpc.aio.AioRpcError) as error:
                            await client.heartbeat(old)
                        self.assertEqual(error.exception.code(), grpc.StatusCode.UNAUTHENTICATED)
                    a = await client.authenticate(str(limited[0]), limited[1])
                    b = await client.authenticate(str(ordinary[0]), ordinary[1])
                    self.assertEqual(await history(stub, metadata, project), prior)
                    self.assertIsNone(await client.take_next(b))
                    roles.release(ordinary[4], owner=owner)
                    roles.assign(RoleAssignmentCreate(project_role_uid=orphan_role.uid,
                                                      runtime_uid=ordinary[0]), owner=owner)
                    self.assertEqual((await client.take_next(b)).message.uid, orphan_uid)
                    safe = await client.take_next(a, idempotent_acceptance=True, host_context_ref="retained")
                    self.assertEqual((safe.message, safe.correlation_uid, safe.offer_count),
                                     (first.message, first.correlation_uid, 4))
                    self.assertTrue(await client.confirm_delivery(safe.message.uid, safe.correlation_uid, a))
                    for uid in ordered:
                        offer = await client.take_next(a)
                        self.assertEqual((offer.message.uid, offer.offer_count), (uid, 1))
                        self.assertTrue(await client.confirm_delivery(uid, offer.correlation_uid, a))
                    self.assertIsNone(await client.take_next(a))
                    final = await history(stub, metadata, project)
                    self.assertEqual(set(final), set(prior))
                    self.assertEqual(final[held_uid], prior[held_uid])
                    used = final[safe.message.uid].attempts[0]
                    self.assertFalse(used.retry_requested)
                    self.assertEqual((used.runtime_uid, used.role_assignment_uid, used.correlation_uid),
                                     (str(limited[0]), str(limited[4]), first.correlation_uid))

            cert, key = _certificate()
            with grpc_listener(restarted, "127.0.0.1:0", certificate=cert, key=key,
                               token=owner_token.encode()) as port:
                asyncio.run(after_restart(cert, port))
            self.assertEqual(counts(redis), after_seed)
            self.assertEqual(redis.dump(unused_key), retained)

    def test_new_input_and_evidence_only_dispositions(self):
        """Preserve attribution while distinguishing a refused input from a lost claim."""
        now = datetime.now(UTC)

        def delivery(*args, **kwargs):
            return DeliveryService(*args, **kwargs, clock=lambda: now)

        with (patch("src.backend.services.lighthouse_node.composition.DeliveryService", side_effect=delivery),
              self._node() as (_, roles, limited, ordinary, project, owner, owner_token, cert, port)):

            async def exercise():
                nonlocal now
                async with node_channel(f"localhost:{port}", cert) as channel:
                    client, stub = RuntimeNodeClient(channel), OwnerCommunicationsServiceStub(channel)
                    metadata = (("authorization", f"Bearer {owner_token}"),)
                    a = await client.authenticate(str(limited[0]), limited[1])
                    b = await client.authenticate(str(ordinary[0]), ordinary[1])
                    new_input = common.DELIVERY_DISPOSITION_NEW_INPUT
                    evidence_only = common.DELIVERY_DISPOSITION_EVIDENCE_ONLY

                    async def send(label):
                        prepared = await stub.PrepareOwnerMessage(wire.PrepareOwnerMessageRequest(
                            draft=common.MessageDraft(project_uid=str(project), content=label,
                                recipient=common.Participant(project_role_uid=str(limited[3]))),
                        ), timeout=4, metadata=metadata)
                        await stub.SubmitOwnerMessage(wire.SubmitOwnerMessageRequest(message=prepared.message),
                                                      timeout=4, metadata=metadata)
                        return prepared.message

                    async def entry(message):
                        reply = await stub.GetOwnerConversation(wire.GetOwnerConversationRequest(
                            project_uid=str(project)), timeout=4, metadata=metadata)
                        return next(row for row in reply.entries if row.envelope.message.uid == message.uid)

                    async def decline(offer, token, *, rejected=False):
                        request = wire.ReportOutcomeRequest(message_uid=offer.message.uid,
                            correlation_uid=offer.correlation_uid, offer_count=offer.offer_count,
                            outcome=common.HANDOFF_OUTCOME_NOT_ACCEPTED)
                        if rejected:
                            with self.assertRaises(grpc.aio.AioRpcError) as failure:
                                await client.call("ReportOutcome", request, token)
                            self.assertIs(failure.exception.code(), grpc.StatusCode.PERMISSION_DENIED)
                        else:
                            await client.call("ReportOutcome", request, token)

                    same = await send("Definitively refused before same-Runtime retry")
                    first = await client.take_next(a)
                    self.assertEqual((first.message, first.offer_count, first.disposition), (same, 1, new_input))
                    await decline(first, a)
                    now += timedelta(seconds=5)
                    second = await client.take_next(a)
                    self.assertEqual((second.message, second.offer_count, second.disposition), (same, 2, new_input))
                    self.assertNotEqual(second.correlation_uid, first.correlation_uid)
                    prior = await entry(same)
                    await decline(first, a, rejected=True)
                    self.assertEqual(await entry(same), prior)
                    self.assertTrue(await client.confirm_delivery(same.uid, first.correlation_uid, a))
                    received = await entry(same)
                    self.assertEqual(received.attempts, prior.attempts)
                    self.assertEqual(received.envelope.status, common.MESSAGE_STATUS_DELIVERED)

                    reassigned = await send("Definitively refused before reassignment")
                    before = await client.take_next(a)
                    await decline(before, a)
                    now += timedelta(seconds=5)
                    roles.release(ordinary[4], owner=owner)
                    replacement = roles.replace_assignment(RoleAssignmentReplace(
                        project_role_uid=limited[3], runtime_uid=ordinary[0], expected_assignment_uid=limited[4],
                    ), owner=owner)
                    offered = await client.take_next(b)
                    self.assertEqual((offered.message, offered.offer_count, offered.disposition),
                                     (reassigned, 2, new_input))
                    self.assertNotEqual(offered.correlation_uid, before.correlation_uid)
                    rows = (await entry(reassigned)).attempts
                    self.assertEqual([row.runtime_uid for row in rows], [str(limited[0]), str(ordinary[0])])
                    self.assertTrue(await client.confirm_delivery(reassigned.uid, offered.correlation_uid, b))

                    uncertain = await send("Committed claim discarded before host dispatch")
                    settings = dict(host_context_ref="retained", idempotent_acceptance=True)
                    await client.take_next(b, **settings)  # Deliberately discard committed claim response.
                    retained, = (await entry(uncertain)).attempts
                    now += timedelta(seconds=120)
                    recovered = await client.take_next(b, **settings)
                    self.assertEqual((recovered.message, recovered.correlation_uid,
                                      recovered.offer_count, recovered.disposition),
                                     (uncertain, retained.correlation_uid, 2, evidence_only))
                    before_report = await entry(uncertain)
                    await decline(recovered, b, rejected=True)
                    self.assertEqual(await entry(uncertain), before_report)
                    roles.replace_assignment(RoleAssignmentReplace(
                        project_role_uid=limited[3], runtime_uid=limited[0], expected_assignment_uid=replacement.uid,
                    ), owner=owner)
                    now += timedelta(seconds=120)
                    self.assertIsNone(await client.take_next(a, **settings))
                    with self.assertRaises(grpc.aio.AioRpcError) as failure:
                        await stub.RequestOwnerRetry(wire.RequestOwnerRetryRequest(message_uid=uncertain.uid),
                                                     timeout=4, metadata=metadata)
                    self.assertIs(failure.exception.code(), grpc.StatusCode.FAILED_PRECONDITION)
                    self.assertEqual(await entry(uncertain), before_report)

            asyncio.run(exercise())

    def test_context_replacement_holds_uncertain_attempt_even_after_owner_retry(self):
        """Check the actual Node with synthetic host references and an elapsed backoff."""
        now = datetime.now(UTC)

        def delivery(*args, **kwargs):
            return DeliveryService(*args, **kwargs, clock=lambda: now)

        with patch("src.backend.services.lighthouse_node.composition.DeliveryService", side_effect=delivery):
            with self._node() as (_, _, limited, _, project, _, owner_token, cert, port):
                async def exercise():
                    nonlocal now
                    async with node_channel(f"localhost:{port}", cert) as channel:
                        client = RuntimeNodeClient(channel)
                        owner = OwnerCommunicationsServiceStub(channel)
                        md = (("authorization", f"Bearer {owner_token}"),)
                        runtime, key, _, role, assignment = limited

                        async def send(content):
                            prepared = await owner.PrepareOwnerMessage(wire.PrepareOwnerMessageRequest(
                                draft=common.MessageDraft(project_uid=str(project), content=content,
                                                          recipient=common.Participant(project_role_uid=str(role))),
                            ), timeout=4, metadata=md)
                            await owner.SubmitOwnerMessage(wire.SubmitOwnerMessageRequest(message=prepared.message),
                                                           timeout=4, metadata=md)
                            return prepared.message.uid

                        async def history():
                            result = await owner.GetOwnerConversation(
                                wire.GetOwnerConversationRequest(project_uid=str(project)), timeout=4, metadata=md,
                            )
                            return {entry.envelope.message.uid: entry for entry in result.entries}

                        token = await client.authenticate(str(runtime), key)
                        old_uid = await send("Uncertain in the old context")
                        old = await client.take_next(token, host_context_ref="old", idempotent_acceptance=True)
                        self.assertEqual(old.message.uid, old_uid)
                        now += timedelta(seconds=120)
                        await owner.RequestOwnerRetry(wire.RequestOwnerRetryRequest(message_uid=old_uid),
                                                      timeout=4, metadata=md)
                        new_uid = await send("Never attempted before context replacement")
                        before = await history()
                        self.assertTrue(before[old_uid].attempts[0].retry_requested)
                        self.assertFalse(before[new_uid].attempts)
                        fresh = await client.authenticate(str(runtime), key)
                        self.assertNotEqual(token, fresh)
                        offer = await client.take_next(fresh, host_context_ref="replacement", idempotent_acceptance=True)
                        self.assertEqual((offer.message.uid, offer.offer_count), (new_uid, 1))
                        self.assertIsNone(await client.take_next(fresh, host_context_ref="replacement",
                                                                 idempotent_acceptance=True))
                        after = await history()
                        self.assertEqual(after[old_uid], before[old_uid])
                        self.assertEqual(after[old_uid].envelope.status, common.MESSAGE_STATUS_PENDING)
                        prior, replacement = after[old_uid].attempts[0], after[new_uid].attempts[0]
                        for attempt, ref, correlation in ((prior, "old", old.correlation_uid),
                                                          (replacement, "replacement", offer.correlation_uid)):
                            self.assertEqual((attempt.runtime_uid, attempt.role_assignment_uid,
                                              attempt.host_context_ref, attempt.correlation_uid),
                                             (str(runtime), str(assignment), ref, correlation))

                asyncio.run(exercise())

    def test_rolled_back_journal_lock_does_not_latch_and_exact_submit_recovers(self):
        """Real lock timeout, bounded lost replies and manual dependency recovery."""
        with self._node(separate_database=True) as (workers, _, limited, ordinary, project, _, owner_token, cert, port):
            async def exercise():
                async with node_channel(f"localhost:{port}", cert) as channel:
                    client = RuntimeNodeClient(channel)
                    owner_stub = OwnerCommunicationsServiceStub(channel)
                    md = (("authorization", f"Bearer {owner_token}"),)
                    token = await client.authenticate(str(limited[0]), limited[1])
                    other = await client.authenticate(str(ordinary[0]), ordinary[1])
                    target = common.Participant(project_role_uid=str(limited[3]))
                    draft = common.MessageDraft(project_uid=str(project), recipient=target, content="Pending claim")
                    prepared = await owner_stub.PrepareOwnerMessage(
                        wire.PrepareOwnerMessageRequest(draft=draft), timeout=4, metadata=md,
                    )
                    await owner_stub.SubmitOwnerMessage(wire.SubmitOwnerMessageRequest(message=prepared.message),
                                                        timeout=4, metadata=md)
                    pending_uid = prepared.message.uid
                    to_owner = common.MessageDraft(project_uid=str(project), recipient=common.Participant(owner=common.Owner()),
                                                   content="Exact submit")
                    prepared = await client.call("PrepareMessage", wire.PrepareMessageRequest(draft=to_owner), token)
                    self.assertEqual(UUID(prepared.message.uid).version, 7)
                    submit = wire.SubmitMessageRequest(message=prepared.message)
                    submit_rpc = client._messages.SubmitMessage
                    writes = []

                    async def capture(request, **kwargs):
                        writes.append(request.SerializeToString())
                        return await submit_rpc(request, **kwargs)

                    claim_rpc = client._messages.TakeNext
                    claims = []

                    async def rollback_then_release(rpc, request, kwargs, expected, verify_empty):
                        with self.database.open() as locks, locks.transactions.transaction():
                            locks.communications.serialize_changes()
                            with self.assertRaises(grpc.aio.AioRpcError) as rolled_back:
                                await rpc(request, **kwargs)
                            self.assertIs(rolled_back.exception.code(), grpc.StatusCode.UNAVAILABLE)
                            self.assertIn(expected, tuple(rolled_back.exception.trailing_metadata()))
                        self.assertTrue(workers.status().ready)
                        with self.resources.transactions.transaction(read_only=True):
                            verify_empty()
                        raise rolled_back.exception

                    def no_claim():
                        self.assertFalse(self.resources.communications.get(UUID(pending_uid)).attempts)

                    async def claim(request, **kwargs):
                        claims.append((request.SerializeToString(), kwargs["metadata"]))
                        if len(claims) == 1:
                            await rollback_then_release(claim_rpc, request, kwargs,
                                                        ("lighthouse-claim-rolled-back", "true"), no_claim)
                        return await claim_rpc(request, **kwargs)

                    client._messages.TakeNext = claim
                    offer = await client.take_next(token, host_context_ref="same-context", idempotent_acceptance=True)
                    self.assertEqual(offer.message.uid, pending_uid)
                    self.assertEqual(claims, [claims[0]] * 2)
                    self.assertEqual(claims[0][1], (("authorization", "Bearer " + token),))
                    client._messages.TakeNext = claim_rpc

                    def no_submit():
                        self.assertIsNone(self.resources.communications.get(UUID(prepared.message.uid)))

                    async def submit_with_rollback(request, **kwargs):
                        if not writes:
                            writes.append(request.SerializeToString())
                            await rollback_then_release(submit_rpc, request, kwargs,
                                                        ("lighthouse-outcome-unknown", "false"), no_submit)
                        return await capture(request, **kwargs)

                    client._messages.SubmitMessage = submit_with_rollback
                    self.assertEqual((await client.call("SubmitMessage", submit, token)).envelope.message, prepared.message)
                    self.assertEqual(writes, [submit.SerializeToString()] * 2)

                    writes.clear()
                    committed = None

                    async def drop_first_reply(request, **kwargs):
                        nonlocal committed
                        response = await capture(request, **kwargs)
                        if len(writes) == 1:
                            committed = response.envelope
                            raise grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), ())
                        return response

                    client._messages.SubmitMessage = drop_first_reply
                    retried = await client.call("SubmitMessage", submit, token)
                    self.assertEqual(retried.envelope, committed)
                    self.assertEqual(writes, [submit.SerializeToString()] * 2)

                    refused = await client.call("PrepareMessage", wire.PrepareMessageRequest(draft=to_owner), other)
                    refused_request = wire.SubmitMessageRequest(message=refused.message)
                    writes.clear()

                    async def drop_then_revoke(request, **kwargs):
                        response = await capture(request, **kwargs)
                        if len(writes) == 1:
                            with self.resources.transactions.transaction():
                                self.resources.registry.save_credential(replace(ordinary[2], revoked_datetime=datetime.now(UTC)))
                            raise grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), ())
                        return response

                    client._messages.SubmitMessage = drop_then_revoke
                    with self.assertRaises(SubmissionUncertainError):
                        await client.call("SubmitMessage", refused_request, other)
                    self.assertEqual(writes, [refused_request.SerializeToString()] * 2)
                    with self.connection() as connection:
                        for recorded in (submit, refused_request):
                            self.assertEqual(connection.scalar(text("SELECT count(*) FROM messages WHERE uid=:uid"),
                                                               {"uid": recorded.message.uid}), 1)

                    # Submit a caller-created v4 Message without calling Prepare for it.
                    client._messages.SubmitMessage = submit_rpc
                    legacy_uid = uuid4()
                    legacy = common.Message(
                        uid=str(legacy_uid), project_uid=str(project),
                        sender=common.Participant(project_role_uid=str(limited[3])),
                        recipient=common.Participant(owner=common.Owner()), content="Direct v4 input",
                    )
                    legacy.created_datetime.FromDatetime(datetime.now(UTC))
                    direct = wire.SubmitMessageRequest(message=legacy)
                    accepted = await client.call("SubmitMessage", direct, token)
                    self.assertEqual(accepted.envelope.message, legacy)
                    self.assertEqual(await client.call("SubmitMessage", direct, token), accepted)
                    with self.connection() as connection:
                        self.assertEqual(connection.scalar(text("SELECT count(*) FROM messages WHERE uid=:uid"),
                                                           {"uid": legacy_uid}), 1)

                    heartbeat = client._participation.Heartbeat
                    started, renewed, host_finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
                    attempts = []

                    async def transient_heartbeat(request, **kwargs):
                        attempts.append(request.session_token == token)
                        if len(attempts) == 1:
                            started.set()
                            raise grpc.aio.AioRpcError(grpc.StatusCode.UNAVAILABLE, (), ())
                        result = await heartbeat(request, **kwargs)
                        renewed.set()
                        return result

                    client._participation.Heartbeat = transient_heartbeat
                    host = asyncio.create_task(host_finish.wait())
                    beat = asyncio.create_task(_heartbeat(client, token, asyncio.get_running_loop().time() - 15))
                    try:
                        await asyncio.wait_for(started.wait(), 2)
                        await asyncio.wait_for(renewed.wait(), 3)
                        self.assertFalse(host.done())
                        self.assertEqual(attempts, [True, True])
                    finally:
                        beat.cancel()
                        host_finish.set()
                        with suppress(asyncio.CancelledError):
                            await beat
                        await host

                    # This disposable database alone refuses new connections. A healthy
                    # follow-up probe cannot clear the dependency-loss latch.
                    workers.database.engine.dispose()
                    with self._admin.connect() as maintenance:
                        maintenance.exec_driver_sql(f'ALTER DATABASE "{self.database_name}" ALLOW_CONNECTIONS false')
                        try:
                            self.assertFalse(workers.status().ready)
                            self.assertTrue(workers.process.reconciliation_required)
                        finally:
                            maintenance.exec_driver_sql(f'ALTER DATABASE "{self.database_name}" ALLOW_CONNECTIONS true')
                    self.assertFalse(workers.status().ready)
                    workers.reconcile_startup()
                    self.assertTrue(workers.status().ready)
                    with self.assertRaises(grpc.aio.AioRpcError) as old:
                        await client.heartbeat(token)
                    self.assertEqual(old.exception.code(), grpc.StatusCode.UNAUTHENTICATED)
                    fresh = await client.authenticate(str(limited[0]), limited[1])
                    await client.heartbeat(fresh)

            asyncio.run(exercise())
