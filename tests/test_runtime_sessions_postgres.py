"""Verify durable exact Session behavior through the disposable PostgreSQL graph."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from threading import Barrier
from types import SimpleNamespace
import os
from uuid import uuid4
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.infrastructure.adapters.runtime_signatures import ALGORITHM, TAG, RuntimeSignatureVerifier, RuntimeWireRequest
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.models.runtime_sessions import SessionChallengeInput, SessionChallengeView, SignedSessionInput, encode_256
from src.backend.services.runtime_sessions import RuntimeSessions
from tests.postgres_fixtures import PostgresTestCase


class _Control:
    def __init__(self, value):
        self.value = value

    def read_ready(self):
        return self.value


@unittest.skipUnless(os.getenv("LIGHTHOUSE_TEST_OWNER_RUNTIME") == "1", "requires disposable runtime role")
class RuntimeSessionPostgresTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.test_runtime = Database(make_url(self.url).set(username="lighthouse_runtime"))
        self.addCleanup(self.test_runtime.dispose)
        self.installation_uid, self.owner_uid, agent = uuid4(), uuid4(), uuid4()
        self.binding = dict(runtime_uid=uuid4(), authentication_key_uid=uuid4(), machine_uid=uuid4(),
                            machine_certificate_uid=uuid4(), association_uid=uuid4())
        self.epoch = 1
        self.audience = f"urn:lighthouse:installation:{self.installation_uid}:runtime:v1"
        self.origin = "https://runtime.fixture.invalid:8443"
        self.certificate = "a"*64
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.der = self.private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        vals = self.binding | dict(agent=agent, installation=self.installation_uid, owner=self.owner_uid,
                                   spki=self.der, key_digest=sha256(self.der).hexdigest(), certificate=self.certificate)
        fixture = (
            "INSERT INTO owners(uid) VALUES (:owner)",
            "INSERT INTO installation_security(uid,owner_uid,authority_epoch,mode) VALUES (:installation,:owner,1,'ready')",
            "INSERT INTO agents(uid,name,description,status) VALUES (:agent,'Fixture agent','','active')",
            """INSERT INTO agent_runtimes(uid,agent_uid,name,description,status)
               VALUES (:runtime_uid,:agent,'Fixture Runtime','','active')""",
            """INSERT INTO machines(uid,name,description,status,operating_system,registered_at)
               VALUES (:machine_uid,'Fixture Machine','','active','',clock_timestamp())""",
            """INSERT INTO runtime_machine_associations(uid,runtime_uid,machine_uid,started_at)
               VALUES (:association_uid,:runtime_uid,:machine_uid,clock_timestamp())""",
            """INSERT INTO runtime_authentication_keys
               (uid,runtime_uid,public_spki,fingerprint,algorithm,authority_epoch,state,created_at,proven_at,activated_at)
               VALUES (:authentication_key_uid,:runtime_uid,:spki,:key_digest,'ecdsa-p256-sha256',1,'active',
                       statement_timestamp(),statement_timestamp(),statement_timestamp())""",
            """INSERT INTO machine_certificates
               (uid,machine_uid,fingerprint,issuer_fingerprint,public_key_fingerprint,serial,authority_epoch,state,
                not_before,not_after,registered_at,observed_at,activated_at)
               VALUES (:machine_certificate_uid,:machine_uid,:certificate,repeat('b',64),repeat('c',64),'aa',1,'active',
                       clock_timestamp()-interval '1 minute',clock_timestamp()+interval '20 minutes',
                       statement_timestamp(),statement_timestamp(),statement_timestamp())""",
        )
        with self.connection() as db:
            for sql in fixture:
                db.execute(text(sql), vals)
        with self.test_runtime.open() as scope, scope.transactions.transaction(read_only=True):
            db = scope.owner_security.current_database()
        self.control = _Control(ReadyOwnerControl(self.installation_uid,self.owner_uid,self.epoch,db))

    def service(self, scope):
        return RuntimeSessions(scope.runtime_sessions, scope.registry, scope.owner_security, self.control,
                               scope.owner_sessions, scope.owner_audit, scope.transactions)

    def issue(self, op, secret, purpose=RuntimeProofPurpose.SESSION_CREATE, session_uid=None):
        cmd = SessionChallengeInput(**self.binding, authority_epoch=self.epoch, audience=self.audience, purpose=purpose,
                                    operation_uid=op, execution_verifier=encode_256(sha256(secret).digest()),
                                    session_uid=session_uid)
        with self.test_runtime.open() as scope:
            return self.service(scope).issue_challenge(cmd,self.certificate)

    def sign(self, challenge, secret, *, extra=None):
        fields = ("expected_session_uid","expected_session_lease_expires_at","expected_fence",
                  "proposed_session_uid","proposed_fence")
        proposal = challenge.model_dump(include=set(fields)) if challenge.proposed_session_uid is not None else None
        data = SignedSessionInput(**self.binding, authority_epoch=self.epoch, audience=self.audience,
                                  operation_uid=challenge.operation_uid, challenge_uid=challenge.challenge_uid,
                                  purpose=challenge.purpose, proposal=proposal,
                                  session_uid=challenge.result_session_uid, session_fence=challenge.result_fence)
        if extra:
            data = data.model_copy(update=extra)
        target = {RuntimeProofPurpose.OPERATION_RECOVERY:"/runtime/v1/operations/recover",
                  RuntimeProofPurpose.SESSION_INSPECT:"/runtime/v1/sessions/inspect"}.get(
                      data.purpose,"/runtime/v1/sessions")
        body = data.model_dump_json().encode()
        msg = SimpleNamespace(method="POST",url=self.origin+target,headers={
            "Content-Type":"application/json","Lighthouse-Runtime":str(data.runtime_uid),
            "Lighthouse-Machine-Certificate":self.certificate,"Authorization":"Bearer "+encode_256(secret),
        })
        key_id = str(data.authentication_key_uid)
        signing = HTTPMessageSigner(signature_algorithm=ALGORITHM,
            key_resolver=MappingKeyResolver(private_keys={key_id:self.private}, public_keys={}))
        signing.sign(
            msg, key_id=key_id, body=body, label="runtime", tag=TAG, nonce=challenge.nonce,
            created=datetime.fromtimestamp(challenge.issued_at,UTC),
            expires=datetime.fromtimestamp(challenge.expires_at,UTC),
            covered_component_ids=("@method","@authority","@target-uri","content-type","content-digest",
                                   "lighthouse-runtime","lighthouse-machine-certificate","authorization"),
        )
        wire = RuntimeWireRequest(target.encode(), body, tuple((k.encode(),v.encode()) for k,v in msg.headers.items()))
        return data, wire

    def settle(self, signed):
        data, wire = signed
        with self.test_runtime.open() as scope:
            service = self.service(scope)
            spki = service.public_key(data,self.certificate)
            proof = RuntimeSignatureVerifier(self.origin).verify(
                wire,key_id=str(data.authentication_key_uid),public_spki=spki,needs_execution_secret=True,
            )
            return service.settle(data,proof,verified_public_spki=spki)

    def test_competing_unproven_proposals_never_reserve_or_rebase_and_recovery_is_original(self):
        material = [(uuid4(),b"a"*32),(uuid4(),b"b"*32)]
        challenges = [self.issue(*values) for values in material]
        self.assertEqual([c.proposed_fence.counter for c in challenges],[1,1])
        self.assertNotEqual(challenges[0].proposed_session_uid,challenges[1].proposed_session_uid)
        self.assertTrue(all(c.expected_session_uid is None for c in challenges))
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),0)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),0)
        requests = [self.sign(c,s) for c,(_,s) in zip(challenges,material,strict=True)]
        parallel_challenges = [self.issue(*values) for values in material]
        with self.assertRaises(RuntimeProofError):
            self.settle(self.sign(challenges[0], b"x"*32))
        barrier = Barrier(2)

        def competing(signed):
            barrier.wait(timeout=5)
            return self.settle(signed)

        with ThreadPoolExecutor(max_workers=2) as workers:
            outcomes = list(workers.map(competing,requests))
        self.assertCountEqual([o.outcome for o in outcomes],[
            RuntimeOperationOutcome.COMMITTED,RuntimeOperationOutcome.STALE,
        ])
        for original, material_pair, result, original_request in zip(challenges,material,outcomes,requests,strict=True):
            op, secret = material_pair
            with self.assertRaises(RuntimeProofError):
                self.settle(original_request)
            recovery = self.issue(op,secret,RuntimeProofPurpose.OPERATION_RECOVERY)
            self.assertIsNone(recovery.proposed_session_uid)
            recovered = self.settle(self.sign(recovery,secret))
            self.assertEqual(result,recovered)
            if result.current:
                self.assertEqual(result.session.uid,original.proposed_session_uid)
                checked = self.issue(op,secret,RuntimeProofPurpose.SESSION_INSPECT,result.session.uid)
                self.assertEqual(self.settle(self.sign(checked,secret)),result)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),1)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),1)
            for extra in parallel_challenges:
                self.assertTrue(db.scalar(text(
                    "SELECT invalidated_at IS NOT NULL FROM runtime_authentication_challenges WHERE uid=:uid"
                ), {"uid": extra.challenge_uid}))

    def test_audit_failure_rolls_back_slot_counter_receipt_and_proof_use(self):
        op, secret = uuid4(), b"z"*32
        challenge = self.issue(op,secret)
        signed = self.sign(challenge,secret)
        with self.connection() as db:
            db.execute(text("""CREATE FUNCTION block_runtime_fixture_audit() RETURNS trigger LANGUAGE plpgsql AS $$
                BEGIN IF NEW.kind='runtime_session_create' THEN RAISE EXCEPTION 'fixture denial'; END IF;
                RETURN NEW; END $$"""))
            db.execute(text("""CREATE TRIGGER fixture_audit BEFORE INSERT ON audit_events
                FOR EACH ROW EXECUTE FUNCTION block_runtime_fixture_audit()"""))
        with self.assertRaises(PersistenceError):
            self.settle(signed)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),0)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),0)
            self.assertIsNone(db.scalar(text("SELECT outcome FROM runtime_authentication_operations")))
            self.assertIsNone(db.scalar(text("SELECT consumed_at FROM runtime_authentication_challenges")))

    def test_current_certificate_revocation_denies_earlier_proof(self):
        op, secret = uuid4(), b"t"*32
        challenge = self.issue(op,secret)
        request = self.sign(challenge,secret)
        with self.connection() as db:
            db.execute(text("UPDATE machine_certificates SET state='revoked',revoked_at=clock_timestamp()"))
        with self.assertRaises(RuntimeProofError):
            self.settle(request)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),0)


    def test_http_response_loss_recovers_original_result_and_has_no_owner_routes(self):
        runtime = create_runtime_app(self.test_runtime, self.control, self.origin)
        drop = True

        async def checkpoint(scope, receive, send):
            nonlocal drop
            if scope.get("path") == "/runtime/v1/sessions" and drop:
                drop = False

                async def withhold(message):
                    if message["type"] == "http.response.body" and not message.get("more_body", False):
                        raise ConnectionError("fixture discarded a committed response")

                await runtime(scope, receive, withhold)
            else:
                await runtime(scope, receive, send)

        op, secret = uuid4(), b"r"*32
        common = {"Content-Type": "application/json", "Lighthouse-Machine-Certificate": self.certificate}

        def submit(client, signed):
            _, request = signed
            fields = {k.decode():v.decode() for k,v in request.headers}
            return client.post(request.raw_target.decode(), headers=fields,content=request.body)

        def issue(client, purpose):
            command = SessionChallengeInput(**self.binding, authority_epoch=self.epoch,audience=self.audience,
                purpose=purpose,operation_uid=op,execution_verifier=encode_256(sha256(secret).digest()))
            response = client.post("/runtime/v1/challenges",headers=common,content=command.model_dump_json())
            self.assertEqual(response.status_code,200,response.text)
            return SessionChallengeView.model_validate(response.json())

        with TestClient(checkpoint,base_url="https://127.0.0.1") as client:
            self.assertEqual(client.get("/api/agents",headers=common).status_code,404)
            created = issue(client, RuntimeProofPurpose.SESSION_CREATE)
            with self.assertRaisesRegex(ConnectionError,"fixture discarded"):
                submit(client,self.sign(created,secret))
            recovered = issue(client, RuntimeProofPurpose.OPERATION_RECOVERY)
            self.assertEqual(recovered.result_session_uid,created.proposed_session_uid)
            self.assertIsNone(recovered.proposed_fence)
            result = submit(client,self.sign(recovered,secret))
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["session"]["uid"],str(created.proposed_session_uid))
            self.assertEqual(result.json()["session"]["lease_expires_at"],
                             recovered.model_dump(mode="json")["result_lease_expires_at"])
            self.assertEqual(client.post("/runtime/v1/challenges?x=1",headers=common,content=b"{}").status_code,404)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),1)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),1)
