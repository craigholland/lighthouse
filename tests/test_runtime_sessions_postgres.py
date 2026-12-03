"""Verify durable exact Session behavior through the disposable PostgreSQL graph."""

import base64
import json
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from threading import Barrier
from time import monotonic, sleep
from types import SimpleNamespace
import os
from unittest.mock import Mock, patch
from uuid import uuid4
import unittest

from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.engine import make_url

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import RegistryConflictError
from src.backend.domain.registry_lifecycle import LifecycleAction, RuntimeStatus
from src.backend.domain.errors.runtime_presence import (
    PresenceAdmissionExhaustedError, PresenceAdmissionHeldError, RuntimePresenceConflictError,
    RuntimePresenceDetailExpiredError,
)
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.owner_operator import OperatorBinding, OperatorOperation
from src.backend.domain.owner_security import OperatorCapability, ReadyOwnerControl, SecurityMode
from src.backend.domain.runtime_trust_inventory import RuntimeTrustInventory, TrustEntry, TrustKind
from src.backend.domain.runtime_presence import PresenceIntent
from src.backend.domain.runtime_operation import RuntimeOperationOutcome, RuntimeProofPurpose
from src.backend.infrastructure.adapters.runtime_signatures import ALGORITHM, TAG, RuntimeSignatureVerifier, RuntimeWireRequest
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.models.runtime_sessions import SessionChallengeInput, SessionChallengeView, SignedSessionInput, encode_256
from src.backend.services.runtime_sessions import RuntimeSessions
from src.backend.services.runtime_presence_issuance import RuntimePresenceIssuance
from src.backend.services.models.runtime_presence import PresenceIssuanceInput, SignedPresenceHeartbeat, SignedPresenceRecovery
from src.backend.services.runtime_presence_settlement import RuntimePresenceSettlement
from src.backend.services.runtime_enrollment import RuntimeEnrollment
from src.backend.services.runtime_metadata import RuntimeMetadata
from src.backend.services.models.runtime_enrollment import PrepareTransition
from src.backend.services.models.runtime_trust_inventory import inventory_bytes, parse_inventory
from src.backend.services.models.registry import AssociateMachine, CloseAssociation, LifecycleChange, RegistryTarget
from src.backend.services.registry_service import RegistryService
from tests.postgres_fixtures import ROOT, PostgresTestCase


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

    def issue(self, op, secret, purpose=RuntimeProofPurpose.SESSION_CREATE, session_uid=None, *, integration_uid=None):
        cmd = SessionChallengeInput(**self.binding, authority_epoch=self.epoch, audience=self.audience, purpose=purpose,
                                    operation_uid=op, execution_verifier=encode_256(sha256(secret).digest()),
                                    session_uid=session_uid, integration_uid=integration_uid)
        with self.test_runtime.open() as scope:
            return self.service(scope).issue_challenge(cmd,self.certificate)

    def sign(self, challenge, secret, *, extra=None):
        fields = ("expected_session_uid","expected_session_lease_expires_at","expected_fence",
                  "proposed_session_uid","proposed_fence")
        proposal = challenge.model_dump(include=set(fields)) if challenge.proposed_session_uid is not None else None
        data = SignedSessionInput(**self.binding, authority_epoch=self.epoch, audience=self.audience,
                                  operation_uid=challenge.operation_uid, challenge_uid=challenge.challenge_uid,
                                  purpose=challenge.purpose, proposal=proposal, mode={
                                      RuntimeProofPurpose.SESSION_CREATE: "create",
                                      RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL: "prepare-replacement",
                                      RuntimeProofPurpose.SESSION_REPLACE: "replace",
                                  }.get(challenge.purpose),
                                  session_uid=challenge.result_session_uid, session_fence=challenge.result_fence,
                                  integration_uid=challenge.integration_uid)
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



    def _select_fixture_integration(self):
        """Create one synthetic immutable selection in this test-owned database."""
        bound, owner_session, owner_grant, owner_operation = (uuid4() for _ in range(4))
        with self.connection() as db:
            fields = dict(runtime=self.binding["runtime_uid"], owner=self.owner_uid, session=owner_session,
                          grant=owner_grant, operation=owner_operation, bound=bound, environment=uuid4())
            db.execute(text("""
                INSERT INTO owner_sessions(uid,owner_uid,authority_epoch,verifier,created_at,last_activity_at)
                VALUES (:session,:owner,1,decode(repeat('ab',32),'hex'),statement_timestamp(),statement_timestamp())
            """), fields)
            db.execute(text("""
                INSERT INTO owner_grants(uid,operation_uid,session_uid,epoch,method,path,body_digest,challenge,
                                         issued_at,expires_at)
                VALUES (:grant,:operation,:session,1,'POST','/fixture',decode(repeat('cd',32),'hex'),
                        decode(repeat('ef',32),'hex'),statement_timestamp(),statement_timestamp()+interval '1 minute')
            """), fields)
            db.execute(text("""
                INSERT INTO runtime_integrations(uid,runtime_uid,agent_uid,adapter_id,adapter_version,
                            protocol_profile_digest,configuration_fingerprint,environment_uid,context_id,
                            owner_operation_uid,bound_at)
                SELECT :bound,r.uid,r.agent_uid,'fixture','test',repeat('1',64),repeat('2',64),:environment,
                       'synthetic',:operation,statement_timestamp() FROM agent_runtimes AS r WHERE r.uid=:runtime
            """), fields)
        return bound

    def test_bound_session_requires_the_exact_signed_integration(self):
        """Never let an omitted or different revision inherit Runtime authority."""
        bound = self._select_fixture_integration()
        op, secret = uuid4(), b"v" * 32
        for supplied in (None, uuid4()):
            with self.assertRaises(RuntimeProofError):
                self.issue(op, secret, integration_uid=supplied)
        challenge = self.issue(op, secret, integration_uid=bound)
        self.assertEqual(challenge.integration_uid, bound)
        for substituted in (None, uuid4()):
            with self.assertRaises(RuntimeProofError):
                self.settle(self.sign(challenge, secret, extra={"integration_uid": substituted}))
        result = self.settle(self.sign(challenge, secret))
        self.assertTrue(result.current)
        self.assertEqual(result.session.integration_uid, bound)
        with self.test_runtime.open() as scope, scope.transactions.transaction(read_only=True):
            presence = scope.runtime_presence.current(result.session.uid, lock=False, include_verifier=False)
            self.assertEqual(presence.integration_uid, bound)
        with self.assertRaises(DBAPIError), self.connection() as db:
            db.execute(text("UPDATE runtime_session_presence SET integration_uid=NULL WHERE session_uid=:uid"),
                       {"uid": result.session.uid})


    def test_presence_issuance_exact_retry_costs_no_charge_at_capacity(self):
        """Concurrent exact requests retain one proof and one charge per authority scope."""
        bound = self._select_fixture_integration()
        op, secret = uuid4(), b"v" * 32
        session = self.settle(self.sign(self.issue(op, secret, integration_uid=bound), secret)).session
        body = {
            **self.binding, "purpose": "heartbeat", "installation_uid": self.installation_uid,
            "authority_epoch": self.epoch, "audience": self.audience, "integration_uid": bound,
            "operation_uid": op, "session_uid": session.uid, "session_fence": session.fence,
            "intent_number": 1, "intent_uid": str(PresenceIntent(session.uid, 1).uid),
            "expected_sequence": 0, "proposed_sequence": 1, "sample_uid": uuid4(),
            "execution_verifier": encode_256(sha256(secret).digest()), "recovery_number": None, "recovery_uid": None,
        }

        def issue(data):
            with self.test_runtime.open() as scope:
                service = RuntimePresenceIssuance(sessions=scope.runtime_sessions, presence=scope.runtime_presence,
                    store=scope.runtime_presence_issuance, registry=scope.registry, security=scope.owner_security,
                    control=self.control, transactions=scope.transactions)
                return service.issue(PresenceIssuanceInput.model_validate(data), self.certificate)

        barrier = Barrier(2)
        def duplicate(_):
            barrier.wait(timeout=5)
            return issue(body)
        with ThreadPoolExecutor(max_workers=2) as workers:
            first, retry = workers.map(duplicate, (1, 2))
        self.assertEqual(first, retry)
        self.assertEqual(first.status.value, "issued")
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 1)
            self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission")).all(), [1, 1])
            self.assertFalse(db.scalar(text("SELECT jsonb_path_exists(pending_intent, '$.**.nonce') FROM runtime_session_presence")))
            db.execute(text("UPDATE runtime_presence_admission SET accepted=array_fill(clock_timestamp(), ARRAY[750])"))
        with self.connection() as db:
            db.execute(text("UPDATE runtime_presence_admission SET accepted=accepted[1:749] "
                            "WHERE machine_certificate_uid IS NULL"))
        self.assertEqual(issue(body), first)
        with TestClient(create_runtime_app(self.test_runtime, self.control, self.origin),
                        base_url="https://127.0.0.1") as http:
            headers = {"Content-Type": "application/json", "Lighthouse-Machine-Certificate": self.certificate}
            payload = PresenceIssuanceInput.model_validate(body).model_dump_json()
            exact = http.post("/runtime/v1/challenges", content=payload, headers=headers)
            self.assertEqual(exact.status_code, 200)
            self.assertEqual(exact.json(), first.model_dump(mode="json"))
            wrong = http.post("/runtime/v1/heartbeats/recover", content=payload, headers=headers)
            self.assertEqual(wrong.status_code, 422)
            alias = http.post("/runtime/v1/challenges?discard=1", content=payload, headers=headers)
            self.assertEqual(alias.status_code, 404)
        with self.assertRaises(RuntimePresenceConflictError):
            issue(body | {"sample_uid": uuid4()})
        recovery = PresenceIntent(session.uid, 1, 1)
        with self.assertRaises(PresenceAdmissionExhaustedError):
            issue(body | {"purpose": "heartbeat_recovery", "recovery_number": 1, "recovery_uid": str(recovery.recovery_uid)})
        with self.connection() as db:
            self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission "
                                            "ORDER BY machine_certificate_uid NULLS FIRST")).all(), [749, 750])
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 1)
            self.assertEqual(db.scalar(text("SELECT current_lease_expires_at FROM runtime_session_presence")),
                             session.lease_expires_at)


        # A full global window must deny even if the certificate has room.
        with self.connection() as db:
            db.execute(text("UPDATE runtime_presence_admission SET accepted=array_fill(clock_timestamp(), "
                            "ARRAY[CASE WHEN machine_certificate_uid IS NULL THEN 750 ELSE 749 END])"))
        with self.assertRaises(PresenceAdmissionExhaustedError):
            issue(body | {"purpose": "heartbeat_recovery", "recovery_number": 1, "recovery_uid": str(recovery.recovery_uid)})
        with self.connection() as db:
            self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission "
                                            "ORDER BY machine_certificate_uid NULLS FIRST")).all(), [750, 749])
            db.execute(text("UPDATE runtime_presence_admission SET accepted=accepted[1:749] "
                            "WHERE machine_certificate_uid IS NULL"))

        # In the isolated test database only: seed a validly shaped certificate
        # window whose newest charge is ahead of the real PostgreSQL clock.
        # The global scope is charged first; the certificate hold must roll it back.
        timestamps = text("SELECT accepted FROM runtime_presence_admission "
                          "ORDER BY machine_certificate_uid NULLS FIRST")
        with self.connection() as db:
            db.execute(text("UPDATE runtime_presence_admission "
                            "SET accepted=ARRAY[clock_timestamp() + interval '30 seconds'] "
                            "WHERE machine_certificate_uid IS NOT NULL"))
            before_hold = db.scalars(timestamps).all()
        with self.assertRaises(PresenceAdmissionHeldError):
            issue(body | {"purpose": "heartbeat_recovery", "recovery_number": 1, "recovery_uid": str(recovery.recovery_uid)})
        with self.connection() as db:
            self.assertEqual(db.scalars(timestamps).all(),before_hold)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")),1)


    def test_presence_budget_upgrade_preserves_scope_windows_and_holds_lossy_downgrade(self):
        """Actual DDL preserves both 600-entry scopes, permits 750, and refuses to discard charges."""
        global_uid, certificate_uid = uuid4(), uuid4()
        def config(db):
            value = Config(str(ROOT / "alembic.ini"))
            value.attributes["connection"] = db
            return value

        rows = text("SELECT uid,machine_certificate_uid,accepted FROM runtime_presence_admission ORDER BY uid")
        with self.connection() as db:
            command.downgrade(config(db), "20261203_17")
            for uid, certificate in ((global_uid, None), (certificate_uid, self.binding["machine_certificate_uid"])):
                db.execute(text("INSERT INTO runtime_presence_admission (uid,machine_certificate_uid,accepted) "
                                "VALUES (:uid,:certificate,array_fill(clock_timestamp(),ARRAY[600]))"),
                           {"uid":uid, "certificate":certificate})
            original = db.execute(rows).all()
            command.upgrade(config(db), "head")
            self.assertEqual(db.execute(rows).all(), original)
            db.execute(text("UPDATE runtime_presence_admission "
                            "SET accepted=accepted || array_fill(clock_timestamp(),ARRAY[150])"))
            full = db.execute(rows).all()
            self.assertEqual([len(row.accepted) for row in full], [750, 750])
            self.assertEqual([row.accepted[:600] for row in full], [row.accepted for row in original])
        with self.assertRaises(DBAPIError), self.connection() as db:
            command.downgrade(config(db), "20261203_17")
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT version_num FROM alembic_version")), "20261203_19")
            self.assertEqual(db.execute(rows).all(), full)
        for uid in (global_uid, certificate_uid):
            for expression in ("accepted || clock_timestamp()", "ARRAY[NULL::timestamptz]"):
                with self.subTest(uid=uid, expression=expression), self.assertRaises(DBAPIError) as denied:
                    with self.connection() as db:
                        db.execute(text(f"UPDATE runtime_presence_admission SET accepted={expression} WHERE uid=:uid"),
                                   {"uid":uid})
                self.assertEqual(denied.exception.orig.sqlstate, "23514")
        with self.connection() as db:
            self.assertEqual(db.execute(rows).all(), full)

    def _age_fixture_receipt(self, session, operation):
        """Seed a retained historical Session with a separately recent current lease."""
        age = timedelta(hours=25)
        with self.connection() as db:
            # Privileged setup only, on this test database. All real checks below
            # run through the normal application connections with guards enabled.
            db.execute(text("ALTER TABLE runtime_authentication_operations DISABLE TRIGGER runtime_history_once"))
            db.execute(text("ALTER TABLE runtime_sessions DISABLE TRIGGER runtime_history_once"))
            db.execute(text("""UPDATE runtime_authentication_operations SET created_at=created_at-:age,
                proposal_expires_at=proposal_expires_at-:age, recovery_expires_at=recovery_expires_at-:age,
                resolved_at=resolved_at-:age WHERE uid=:uid"""), {"age":age,"uid":operation})
            db.execute(text("""UPDATE runtime_sessions SET created_at=created_at-:age,
                lease_expires_at=lease_expires_at-:age WHERE uid=:uid"""), {"age":age,"uid":session.uid})
            db.execute(text("""UPDATE runtime_session_presence SET
                last_accepted_at=clock_timestamp()-interval '15 seconds',
                current_lease_expires_at=clock_timestamp()+interval '45 seconds'
                WHERE session_uid=:uid"""), {"uid":session.uid})
            db.execute(text("ALTER TABLE runtime_sessions ENABLE TRIGGER runtime_history_once"))
            db.execute(text("ALTER TABLE runtime_authentication_operations ENABLE TRIGGER runtime_history_once"))
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            scope.runtime_sessions.redact_expired_verifiers()
            self.assertIsNone(scope.runtime_sessions.operation(operation, lock=False).execution_verifier)
        return session.model_copy(update={"created_at":session.created_at-age,
                                          "lease_expires_at":session.lease_expires_at-age})

    def test_signed_presence_renewal_and_recovery_close_without_replay(self):
        """Actual PG and RFC signatures: one accepted renewal, signed recoveries never renew."""
        self._exercise_presence(historical=False)

    def test_busy_historical_session_renews_after_original_receipt_cutoff(self):
        """A 25-hour-old receipt is gone while Busy presence still uses the current lease."""
        self._exercise_presence(historical=True)

    def test_presence_expiration_is_rechecked_after_real_registry_lock_wait(self):
        """Proof verification and a prior live read cannot extend an expired lease."""
        self._exercise_presence(historical=False, expire_while_waiting=True)

    def _wait_past_presence_lease(self, sender, session_uid, *, deadline=None):
        """Hold the real Registry lock until a separately sampled PG deadline has passed."""
        with self.connection() as db:
            if deadline is None:
                before = db.execute(text("""UPDATE runtime_session_presence
                    SET current_lease_expires_at=clock_timestamp()+interval '3 seconds'
                    WHERE session_uid=:uid RETURNING current_lease_expires_at,sequence,closed_intent_number"""),
                    {"uid":session_uid}).one()
                deadline = before[0]
            else:
                before = db.execute(text("""SELECT current_lease_expires_at,sequence,closed_intent_number
                    FROM runtime_session_presence WHERE session_uid=:uid"""), {"uid":session_uid}).one()
            audit_before = db.scalar(text("SELECT count(*) FROM audit_events"))
        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.test_runtime.open() as blocker, blocker.transactions.transaction():
                blocker.registry.serialize()
                pending = executor.submit(sender)
                seen_until = monotonic()+2
                with self.connection() as observer:
                    while monotonic()<seen_until:
                        if observer.scalar(text("""SELECT EXISTS (SELECT 1 FROM pg_locks
                            WHERE locktype='advisory' AND NOT granted
                            AND database=(SELECT oid FROM pg_database WHERE datname=current_database()))""")):
                            break
                        sleep(.02)
                    else:
                        self.fail("No real heartbeat lock waiter observed")
                    self.assertLess(observer.scalar(text("SELECT clock_timestamp()")),deadline)
                    wait_until = monotonic()+5
                    while observer.scalar(text("SELECT clock_timestamp()")) < deadline:
                        if monotonic() >= wait_until:
                            self.fail("Disposable PostgreSQL deadline did not pass within the test bound")
                        sleep(.025)
            with self.assertRaises(RuntimeProofError):
                pending.result(timeout=5)
        with self.connection() as db:
            self.assertEqual(db.execute(text("""SELECT current_lease_expires_at,sequence,closed_intent_number
                FROM runtime_session_presence WHERE session_uid=:uid"""),{"uid":session_uid}).one(),before)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")),0)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM audit_events")),audit_before)

    def test_presence_settlement_rechecks_revoked_leaf_after_public_key_read(self):
        """A prechecked proof loses authority after a committed certificate revocation."""
        self._exercise_presence(historical=False, cutover="leaf")

    def test_presence_settlement_rechecks_suspension_and_reactivation_after_public_key_read(self):
        """Committing a lifecycle cascade between proof lookup and settlement retires the old Session."""
        self._exercise_presence(historical=False, cutover="runtime")

    def test_presence_settlement_rechecks_key_revocation_after_public_key_read(self):
        self._exercise_presence(historical=False, cutover="key")

    def test_presence_settlement_rechecks_closed_association_after_public_key_read(self):
        self._exercise_presence(historical=False, cutover="association")

    def test_presence_settlement_rechecks_parent_agent_suspension_after_public_key_read(self):
        self._exercise_presence(historical=False, cutover="agent")

    def test_presence_settlement_rechecks_machine_retirement_after_public_key_read(self):
        self._exercise_presence(historical=False, cutover="machine")

    def test_presence_certificate_expiry_is_rechecked_after_real_lock_wait(self):
        """Authoritative certificate metadata expires while proof and lease stay live; no TLS claim."""
        fixture = self._prepare_presence()
        request = fixture.body(1, 0)
        issued = fixture.issue(request)
        with self.connection() as db:
            deadline = db.scalar(text("""UPDATE machine_certificates
                SET not_after=clock_timestamp()+interval '3 seconds' RETURNING not_after"""))
        self.assertLess(deadline.timestamp(), issued.expires_at)
        self._wait_past_presence_lease(lambda: fixture.signed(request, issued), fixture.session.uid, deadline=deadline)

    def test_presence_nonce_expiry_is_rechecked_with_live_lease_after_real_lock_wait(self):
        """Issue a genuinely short descriptor, then keep only the fixture lease live across its expiry."""
        fixture = self._prepare_presence()
        request = fixture.body(1, 0)
        with self.connection() as db:
            db.execute(text("UPDATE runtime_session_presence "
                            "SET current_lease_expires_at=clock_timestamp()+interval '3 seconds'"))
        issued = fixture.issue(request)
        with self.connection() as db:
            deadline = db.scalar(text("SELECT expires_at FROM runtime_presence_challenges"))
            db.execute(text("UPDATE runtime_session_presence "
                            "SET current_lease_expires_at=clock_timestamp()+interval '60 seconds'"))
        self.assertEqual(int(deadline.timestamp()), issued.expires_at)
        self._wait_past_presence_lease(lambda: fixture.signed(request, issued), fixture.session.uid, deadline=deadline)

    def test_failed_issuance_transaction_leaves_no_charge_or_descriptor(self):
        """An actual rollback before commit differs from the already-covered lost committed response."""
        from src.backend.infrastructure.database.repositories.runtime_presence_issuance import SqlRuntimePresenceIssuanceStore

        fixture = self._prepare_presence()
        request = fixture.body(1, 0)
        with patch.object(SqlRuntimePresenceIssuanceStore, "save_slots", return_value=False):
            with self.assertRaises(PersistenceError):
                fixture.issue(request)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 0)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_admission")), 0)
            self.assertEqual(db.execute(text("SELECT pending_intent,closed_intent,recovery_intent "
                                            "FROM runtime_session_presence")).one(), (None, None, None))
        issued = fixture.issue(request)
        self.assertEqual(fixture.issue(request), issued)
        self.assertEqual(fixture.signed(request, issued).sequence, 1)
        with self.connection() as db:
            self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission")).all(), [1, 1])

    def test_expired_recovery_child_advances_once_after_lost_issuance_reply(self):
        """Retry the exact committed child, let it expire, then use only its next numbered successor."""
        fixture = self._prepare_presence()
        parent = fixture.body(1, 0)
        first = fixture.recovery(parent, 1)
        with self.connection() as db:
            db.execute(text("UPDATE runtime_session_presence "
                            "SET current_lease_expires_at=clock_timestamp()+interval '2 seconds'"))
        lost = fixture.issue(first)  # Committed result withheld from the hypothetical client.
        self.assertEqual(fixture.issue(first), lost)
        with self.connection() as db:
            deadline = db.scalar(text("SELECT expires_at FROM runtime_presence_challenges"))
            db.execute(text("UPDATE runtime_session_presence "
                            "SET current_lease_expires_at=clock_timestamp()+interval '60 seconds'"))
            until = monotonic()+4
            while db.scalar(text("SELECT clock_timestamp()")) < deadline:
                if monotonic() >= until:
                    self.fail("Recovery child did not expire within its fixture bound")
                sleep(.025)
        terminal = fixture.issue(first)
        self.assertEqual((terminal.status.value, terminal.nonce), ("expired", None))
        second = fixture.recovery(parent, 2)
        next_proof = fixture.issue(second)
        self.assertNotEqual(next_proof.challenge_uid, lost.challenge_uid)
        self.assertEqual(fixture.issue(second), next_proof)
        with self.assertRaises(RuntimePresenceDetailExpiredError):
            fixture.issue(first)
        result = fixture.signed(second, next_proof)
        self.assertEqual((result.outcome.value, result.closed_intent_number), ("not_accepted", 1))
        with self.connection() as db:
            self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission")).all(), [2, 2])
            self.assertEqual(db.scalar(text("SELECT sequence FROM runtime_session_presence")), 0)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")), 0)

    def test_observation_pruning_preserves_nonempty_audit_and_authority_history(self):
        """Pressure the disposable observation cache, never use empty security tables as a witness."""
        fixture = self._prepare_presence()
        first = fixture.body(1, 0)
        fixture.signed(first, fixture.issue(first))
        # Seed populated, valid durable ledgers independently of the operational
        # cache. Publication/authentication are exercised through real services
        # elsewhere; this case isolates pruning's table ownership.
        manifest, revision, evidence = uuid4(), uuid4(), uuid4()
        document = json.dumps({"version":1,"claims":[]}, separators=(",", ":"))
        with self.connection() as db:
            owner_operation = db.scalar(text("SELECT operation_uid FROM owner_grants LIMIT 1"))
            values = dict(manifest=manifest, revision=revision, evidence=evidence,
                          runtime=self.binding["runtime_uid"], owner=self.owner_uid,
                          operation=owner_operation, document=document,
                          digest=sha256(document.encode()).digest())
            db.execute(text("""INSERT INTO capability_manifests
                (uid,agent_uid,runtime_uid,high_water,confirmed_epoch)
                SELECT :manifest,agent_uid,uid,0,0 FROM agent_runtimes WHERE uid=:runtime"""), values)
            db.execute(text("""INSERT INTO capability_manifest_revisions
                (uid,manifest_uid,ordinal,document,digest,owner_uid,owner_operation_uid,accepting_epoch,recorded_at)
                VALUES (:revision,:manifest,1,CAST(:document AS jsonb),:digest,:owner,:operation,1,clock_timestamp())"""), values)
            db.execute(text("UPDATE capability_manifests SET revision_uid=:revision,high_water=1,confirmed_epoch=1 "
                            "WHERE uid=:manifest"), values)
            db.execute(text("""INSERT INTO capability_verifications
                (uid,manifest_uid,revision_uid,capability,claim_kind,profile,criterion_digest,scope_digest,
                 record_kind,owner_uid,owner_operation_uid,accepting_epoch,recorded_at,outcome,report,tested_at)
                VALUES (:evidence,:manifest,:revision,'heartbeat','integration','manifest_structure_v1',
                        :digest,:digest,'accepted_result',:owner,:operation,1,clock_timestamp(),'passed',
                        '{"fixture":"retained historical result"}'::jsonb,statement_timestamp())"""), values)
        durable_tables = ("audit_events", "runtime_sessions", "runtime_authentication_operations",
                          "runtime_authentication_keys", "machine_certificates", "runtime_integrations",
                          "capability_manifests", "capability_manifest_revisions", "capability_verifications")
        with self.connection() as db:
            before = {name:db.execute(text(f"SELECT * FROM {name} ORDER BY uid")).all() for name in durable_tables}
            self.assertTrue(all(before.values()))
            db.execute(text("""INSERT INTO runtime_observations
                (uid,presence_uid,runtime_uid,integration_uid,recorded_at,snapshot)
                SELECT gen_random_uuid(),presence_uid,runtime_uid,integration_uid,
                       recorded_at-(n*interval '1 second'),snapshot
                FROM runtime_observations CROSS JOIN generate_series(1,260) AS n"""))
            db.execute(text("""INSERT INTO runtime_observations
                (uid,presence_uid,runtime_uid,integration_uid,recorded_at,snapshot)
                SELECT gen_random_uuid(),presence_uid,runtime_uid,integration_uid,
                       recorded_at-interval '8 days',snapshot FROM runtime_observations LIMIT 1"""))
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")), 262)
        second = fixture.body(2, 1)
        receipt = fixture.signed(second, fixture.issue(second))
        self.assertEqual(receipt.sequence, 2)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")), 256)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations "
                                           "WHERE recorded_at < clock_timestamp()-interval '7 days'")), 0)
            after = {name:db.execute(text(f"SELECT * FROM {name} ORDER BY uid")).all() for name in durable_tables}
            self.assertEqual(after, before)

    def test_rotation_activation_fences_prechecked_heartbeat(self):
        self._presence_transition_order(kind="rotate", transition_first=True)

    def test_heartbeat_does_not_rebase_preapproved_rotation(self):
        self._presence_transition_order(kind="rotate", transition_first=False)

    def test_migration_activation_fences_prechecked_heartbeat(self):
        self._presence_transition_order(kind="migrate", transition_first=True)

    def test_heartbeat_does_not_rebase_preapproved_migration(self):
        self._presence_transition_order(kind="migrate", transition_first=False)

    def _presence_transition_order(self, *, kind, transition_first):
        """Use real signed candidate enrollment and activation around an original signed pulse."""
        fixture = self._prepare_presence()
        draining = self._seed_draining()
        parent = fixture.body(1, 0)
        issued = fixture.issue(parent)
        if kind == "rotate":
            machine, certificate, leaf = self.binding["machine_uid"], self.binding["machine_certificate_uid"], self.certificate
        else:
            machine, certificate, leaf = self._destination()
        plan = self._plan(kind, machine, certificate)
        with TestClient(create_runtime_app(self.test_runtime, self.control, self.origin),
                        base_url="https://127.0.0.1") as client:
            auth, private, fingerprint, query = self._upload_transition(client, plan, leaf)
            candidate = self._prove_transition(client, query, private, fingerprint, leaf)
        activated = None

        def activate():
            nonlocal activated
            activated = self._settle_transition(auth.transition_uid)

        if transition_first:
            with self.assertRaises(RuntimeProofError):
                fixture.signed(parent, issued, before_settlement=activate)
        else:
            self.assertEqual(fixture.signed(parent, issued).sequence, 1)
            activate()
        self.assertEqual(activated.state.value, "activated")
        with self.assertRaises(RuntimeProofError):
            fixture.issue(fixture.recovery(parent, 1))
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")), "key_transition")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), fixture.session.fence.counter+1)
            self.assertEqual(str(db.scalar(text("SELECT uid FROM runtime_authentication_keys WHERE state='active'"))),
                             candidate["authentication_key_uid"])
            self.assertEqual(db.execute(text("SELECT sequence,execution_verifier FROM runtime_session_presence")).one(),
                             (0 if transition_first else 1, None))
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions WHERE terminated_at IS NULL")), 0)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_machine_associations WHERE ended_at IS NULL")), 1)
            self.assertEqual(self._read_mode(db), draining)

    def _read_mode(self, db):
        """Read the complete durable participation decision independently of presence."""
        return tuple(db.execute(text("SELECT participation_mode,participation_version,"
            "participation_owner_operation_uid,participation_changed_at,participation_recovery_uid "
            "FROM agent_runtimes WHERE uid=:uid"), {"uid":self.binding["runtime_uid"]}).one())

    def _seed_draining(self):
        """Seed explicit prior Owner intent; transitions must preserve every field."""
        with self.connection() as db:
            session = db.scalar(text("SELECT uid FROM owner_sessions WHERE revoked_at IS NULL"))
            if session is None:
                session = uuid4()
                db.execute(text("INSERT INTO owner_sessions(uid,owner_uid,authority_epoch,verifier,created_at,last_activity_at) "
                    "VALUES (:uid,:owner,1,:verifier,statement_timestamp(),statement_timestamp())"),
                    {"uid":session,"owner":self.owner_uid,"verifier":sha256(session.bytes).digest()})
            operation = uuid4()
            db.execute(text("""INSERT INTO owner_grants
                (uid,operation_uid,session_uid,epoch,method,path,body_digest,challenge,issued_at,expires_at)
                VALUES (:grant,:op,:session,1,'POST','/synthetic-mode',:digest,:digest,
                        statement_timestamp(),statement_timestamp()+interval '1 minute')"""),
                {"grant":uuid4(),"op":operation,"session":session,"digest":sha256(operation.bytes).digest()})
            db.execute(text("UPDATE agent_runtimes SET participation_mode='draining',participation_version=7,"
                "participation_owner_operation_uid=:op,participation_changed_at=clock_timestamp() WHERE uid=:uid"),
                {"op":operation,"uid":self.binding["runtime_uid"]})
            return self._read_mode(db)

    def test_presence_recovery_closes_never_issued_parent_and_prunes_terminal_detail(self):
        """Exercise recovery-first, child exact retries and the old-parent 410 boundary."""
        self._exercise_presence(historical=False, recovery_first=True)

    def test_presence_exact_issuance_and_charge_survive_fresh_worker_pool(self):
        """A new API composition returns the committed descriptor after a lost reply."""
        self._exercise_presence(historical=False, new_worker=True)

    def test_competing_signed_heartbeats_accept_one_sequence_without_second_renewal(self):
        """A single pre-issued proof settles once even across two Runtime-role transactions."""
        self._exercise_presence(historical=False, concurrent=True)

    def test_heartbeat_commit_does_not_rebase_preapproved_replacement(self):
        """The heartbeat can win first without changing the exact replacement receipt."""
        self._exercise_presence(historical=False, replacement_first=False)

    def test_replacement_commit_fences_prechecked_old_heartbeat(self):
        """A prepared heartbeat cannot renew after replacement wins serialization."""
        self._exercise_presence(historical=False, replacement_first=True)

    def _prepare_presence(self, *, historical=False):
        """Prepare an enrolled fixture and real signature path without settling a pulse."""
        bound = self._select_fixture_integration()
        op, secret = uuid4(), b"p" * 32
        session = self.settle(self.sign(self.issue(op, secret, integration_uid=bound), secret)).session
        if historical:
            session = self._age_fixture_receipt(session, op)
            retired = self.issue(op, secret, RuntimeProofPurpose.OPERATION_RECOVERY, integration_uid=bound)
            self.assertIsNone(retired.result_session_uid)
            _, wire = self.sign(retired, secret)
            with TestClient(create_runtime_app(self.test_runtime, self.control, self.origin),
                            base_url="https://127.0.0.1") as client:
                fields = {key.decode(): value.decode() for key, value in wire.headers}
                response = client.post(wire.raw_target.decode(), headers=fields, content=wire.body)
                self.assertEqual((response.status_code,response.json()),
                                 (410, {"code":"runtime_result_retention_elapsed"}))
        operation_state = "busy" if historical else "idle"
        base = {
            **self.binding, "purpose": "heartbeat", "installation_uid": self.installation_uid,
            "authority_epoch": self.epoch, "audience": self.audience, "integration_uid": bound,
            "operation_uid": op, "session_uid": session.uid, "session_fence": session.fence,
            "execution_verifier": encode_256(sha256(secret).digest()), "recovery_number": None, "recovery_uid": None,
        }

        def body(number, expected):
            return base | {"intent_number": number, "intent_uid": str(PresenceIntent(session.uid, number).uid),
                           "expected_sequence": expected, "proposed_sequence": expected+1, "sample_uid": uuid4()}

        def recovery(parent, count):
            intent = PresenceIntent(session.uid, parent["intent_number"], count)
            return parent | {"purpose": "heartbeat_recovery", "recovery_number": count, "recovery_uid": str(intent.recovery_uid)}

        def issue(raw):
            with self.test_runtime.open() as scope:
                svc = RuntimePresenceIssuance(sessions=scope.runtime_sessions, presence=scope.runtime_presence,
                    store=scope.runtime_presence_issuance, registry=scope.registry, security=scope.owner_security,
                    control=self.control, transactions=scope.transactions)
                return svc.issue(PresenceIssuanceInput.model_validate(raw), self.certificate)

        def signed(raw, challenge, *, before_settlement=None):
            base_request = raw | {"challenge_uid": challenge.challenge_uid}
            if raw["purpose"] == "heartbeat":
                def dim(value):
                    return {"sample_uid": uuid4(), "sequence": 1, "age_ms": 0, "source": "adapter_observed",
                            "value": value, "inference": None, "diagnostic_code": None}
                envelope_uid = base_request.pop("sample_uid")
                request = SignedPresenceHeartbeat.model_validate(base_request | {"observation": {
                    "sample_uid": envelope_uid, "sequence": raw["proposed_sequence"], "context_generation_uid": None,
                    "context_generation_source": "unknown", "observer_generation_uid": uuid4(),
                    "connector_health": dim("healthy"), "context_availability": dim("available"),
                    "operational_state": dim(operation_state), "adapter_version": "test", "environment_fingerprint": "b"*64,
                    "manifest_revision_uid": None,
                    "capability_proposals": [{"name":"heartbeat","kind":"integration","source":"adapter",
                                              "version":"test","digest":"d"*64}],
                    "technical_reports": [],
                }})
                path = "/runtime/v1/heartbeats"
            else:
                request = SignedPresenceRecovery.model_validate(base_request)
                path = "/runtime/v1/heartbeats/recover"
            payload = request.model_dump_json().encode()
            ms = SimpleNamespace(method="POST", url=self.origin+path, headers={
                "Content-Type": "application/json", "Lighthouse-Runtime": str(request.runtime_uid),
                "Lighthouse-Machine-Certificate": self.certificate, "Authorization": "Bearer " + encode_256(secret),
            })
            key_id = str(request.authentication_key_uid)
            signer = HTTPMessageSigner(signature_algorithm=ALGORITHM,
                key_resolver=MappingKeyResolver(private_keys={key_id:self.private}, public_keys={}))
            signer.sign(ms, key_id=key_id, body=payload, label="runtime", tag=TAG, nonce=challenge.nonce,
                created=datetime.fromtimestamp(challenge.issued_at,UTC), expires=datetime.fromtimestamp(challenge.expires_at,UTC),
                covered_component_ids=("@method","@authority","@target-uri","content-type","content-digest",
                                       "lighthouse-runtime","lighthouse-machine-certificate","authorization"))
            wire = RuntimeWireRequest(path.encode(), payload, tuple((k.encode(),v.encode()) for k,v in ms.headers.items()))
            with self.test_runtime.open() as scope:
                service = RuntimePresenceSettlement(sessions=scope.runtime_sessions, presence=scope.runtime_presence,
                    store=scope.runtime_presence_issuance, observations=scope.runtime_observations, registry=scope.registry,
                    security=scope.owner_security, control=self.control, transactions=scope.transactions)
                spki = service.public_key(request.issuance(), self.certificate)
                proof = RuntimeSignatureVerifier(self.origin).verify(wire, key_id=key_id, public_spki=spki,
                                                                     needs_execution_secret=True)
                if before_settlement is not None:
                    before_settlement()
                return service.settle(request, proof, verified_spki=spki)

        return SimpleNamespace(session=session, body=body, recovery=recovery, issue=issue, signed=signed,
                               bound=bound, op=op, secret=secret, operation_state=operation_state)

    def _exercise_presence(self, *, historical, expire_while_waiting=False,
                           cutover=None, recovery_first=False, new_worker=False, concurrent=False,
                           replacement_first=None):
        """Use the same real signing/renewal path in both original and aged tests."""
        fixture = self._prepare_presence(historical=historical)
        session, body, recovery = fixture.session, fixture.body, fixture.recovery
        issue, signed = fixture.issue, fixture.signed
        bound, op, secret, operation_state = fixture.bound, fixture.op, fixture.secret, fixture.operation_state
        first = body(1, 0)
        if recovery_first:
            child = recovery(first, 1)
            proof = issue(child)
            self.assertEqual(issue(child), proof)
            with self.assertRaises(RuntimePresenceConflictError):
                issue(recovery(first, 2))
            decision = signed(child, proof)
            self.assertEqual((decision.outcome.value, decision.closed_intent_number, decision.receipt),
                             ("not_accepted", 1, None))
            self.assertEqual((issue(first).status.value, issue(first).nonce), ("closed", None))
            next_child = recovery(body(2, 0), 1)
            self.assertEqual(signed(next_child, issue(next_child)).outcome.value, "not_accepted")
            with self.assertRaises(RuntimePresenceDetailExpiredError):
                issue(first)
            with self.connection() as db:
                self.assertEqual(db.execute(text("SELECT sequence, closed_intent_number, current_lease_expires_at "
                                                "FROM runtime_session_presence")).one(),
                                 (0, 2, session.lease_expires_at))
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 0)
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")), 0)
                self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission")).all(),
                                 [2, 2])
            return
        issued = issue(first)
        if replacement_first is not None:
            draining = self._seed_draining()
            replacement_op, next_secret = uuid4(), b"q" * 32
            proposal = self.issue(replacement_op, next_secret, RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL,
                                  session.uid, integration_uid=bound)
            self.settle(self.sign(proposal, next_secret))
            self._approve_fixture_replacement(replacement_op, proposal, next_secret)
            armed = self.issue(replacement_op, next_secret, RuntimeProofPurpose.SESSION_REPLACE, session.uid,
                              integration_uid=bound)
            activated = None

            def replace_slot():
                nonlocal activated
                activated = self.settle(self.sign(armed, next_secret))

            if replacement_first:
                with self.assertRaises(RuntimeProofError):
                    signed(first, issued, before_settlement=replace_slot)
            else:
                self.assertEqual(signed(first, issued).sequence, 1)
                replace_slot()
            self.assertEqual(activated.session.uid, proposal.proposed_session_uid)
            self.assertEqual(activated.session.fence.counter, session.fence.counter + 1)
            with self.assertRaises(RuntimeProofError):
                signed(first, issued)
            with self.connection() as db:
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions WHERE terminated_at IS NULL")), 1)
                self.assertEqual(db.execute(text("SELECT sequence, execution_verifier "
                                                "FROM runtime_session_presence WHERE session_uid=:uid"),
                                            {"uid":session.uid}).one(),
                                 (0 if replacement_first else 1, None))
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")),
                                 0 if replacement_first else 1)
                self.assertEqual(self._read_mode(db), draining)
            return
        if new_worker:
            # No prior application/limiter instance is reused; the PG state is the same.
            new_db = Database(make_url(self.url).set(username="lighthouse_runtime"))
            self.addCleanup(new_db.dispose)
            payload = PresenceIssuanceInput.model_validate(first).model_dump_json()
            with TestClient(create_runtime_app(new_db, self.control, self.origin),
                            base_url="https://127.0.0.1") as http:
                reply = http.post("/runtime/v1/challenges", content=payload, headers={
                    "Content-Type": "application/json", "Lighthouse-Machine-Certificate": self.certificate,
                })
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.json(), issued.model_dump(mode="json"))
            with self.connection() as db:
                self.assertEqual(db.scalars(text("SELECT cardinality(accepted) FROM runtime_presence_admission")).all(),
                                 [1, 1])
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 1)
                self.assertEqual(db.execute(text("SELECT sequence, closed_intent_number, current_lease_expires_at "
                                                "FROM runtime_session_presence")).one(),
                                 (0, 0, session.lease_expires_at))
            return
        if cutover is not None:
            def change_authority():
                if cutover == "leaf":
                    self._revoke_authority(self.binding["machine_certificate_uid"], certificate=True)
                elif cutover == "key":
                    self._revoke_authority(self.binding["authentication_key_uid"], certificate=False)
                elif cutover == "association":
                    with self.test_runtime.open() as scope:
                        registry = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
                        registry.change_association(RegistryTarget(uid=self.binding["runtime_uid"]),
                            CloseAssociation(expected_uid=self.binding["association_uid"]), Mock())
                elif cutover == "agent":
                    with self.connection() as db:
                        self.binding["agent_uid"] = db.scalar(text("SELECT agent_uid FROM agent_runtimes"))
                    self._registry_change(target="agent", action=LifecycleAction.SUSPEND)
                elif cutover == "machine":
                    self._registry_change(target="machine", action=LifecycleAction.RETIRE)
                elif cutover == "runtime":
                    self._registry_change(target="runtime", action=LifecycleAction.SUSPEND)
                    self._registry_change(target="runtime", action=LifecycleAction.REACTIVATE)
                else:
                    self.fail("Unknown fixture authority change")

            with self.assertRaises(RuntimeProofError):
                signed(first, issued, before_settlement=change_authority)
            with self.assertRaises(RuntimeProofError):
                issue(recovery(first, 1))
            with self.connection() as db:
                self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")),
                                 {"leaf":"certificate_revoked", "key":"key_revoked",
                                  "association":"association_closed", "agent":"agent_suspended",
                                  "machine":"machine_retired", "runtime":"runtime_suspended"}[cutover])
                self.assertEqual(db.execute(text("SELECT sequence, closed_intent_number, execution_verifier "
                                                "FROM runtime_session_presence")).one(), (0, 0, None))
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")), 0)
            return
        if expire_while_waiting:
            inspection = self.issue(op, secret, RuntimeProofPurpose.SESSION_INSPECT, session.uid,
                                    integration_uid=bound)
            self._wait_past_presence_lease(lambda: signed(first,issued),session.uid)
            recovery_request = recovery(first,1)
            with self.assertRaises(RuntimeProofError):
                issue(recovery_request)
            with self.assertRaises(RuntimeProofError):
                self.settle(self.sign(inspection, secret))
            return
        if concurrent:
            prepared = Barrier(2)
            def competing():
                try:
                    return signed(first, issued, before_settlement=lambda: prepared.wait(timeout=5))
                except RuntimeProofError:
                    return None

            with ThreadPoolExecutor(max_workers=2) as pool:
                left, right = pool.submit(competing), pool.submit(competing)
                results = [left.result(timeout=10), right.result(timeout=10)]
            accepted = [result for result in results if result is not None]
            self.assertEqual(len(accepted), 1)
            receipt = accepted[0]
        else:
            receipt = signed(first, issued)
        self.assertEqual((receipt.intent_number, receipt.sequence, receipt.participation_version), (1, 1, 0))
        self.assertGreater(receipt.lease_expires_at, session.lease_expires_at)
        inspection = self.issue(op, secret, RuntimeProofPurpose.SESSION_INSPECT, session.uid, integration_uid=bound)
        inspected = self.settle(self.sign(inspection, secret))
        self.assertEqual(inspected.session, session)
        self.assertEqual(inspected.current_presence.lease_expires_at, receipt.lease_expires_at)
        self.assertEqual(inspected.current_presence.heartbeat_sequence, 1)
        with self.test_runtime.open() as scope, scope.transactions.transaction(read_only=True):
            runtime_uid = self.binding["runtime_uid"]
            now = scope.owner_sessions.now()
            live = scope.runtime_metadata.presence(runtime_uid, 1, now)
            self.assertEqual((live["connection"], live["operational_state"]["value"]), ("connected", operation_state))
            self.assertEqual(live["last_accepted_at"], receipt.accepted_at)
            from src.backend.domain.runtime_capability_manifest import ManifestSubject
            candidates = scope.runtime_capabilities.observed_claims(ManifestSubject.RUNTIME,runtime_uid,first["sample_uid"],1)
            self.assertEqual(len(candidates),1)
            self.assertEqual(candidates[0].implementation_source,"sha256:"+"d"*64)
            self.assertEqual(live["proposal_sample_uid"],str(first["sample_uid"]))
            self.assertEqual(scope.runtime_capabilities.observed_claims(ManifestSubject.RUNTIME,uuid4(),first["sample_uid"],1),())
            self.assertEqual(scope.runtime_capabilities.observed_claims(ManifestSubject.RUNTIME,runtime_uid,first["sample_uid"],2),())
            scope_factors = scope.runtime_metadata.known_verification_factors(runtime_uid,1,now)
            self.assertEqual(scope_factors["integration_uid"],str(bound))
            self.assertEqual(scope_factors["authentication_key_uid"],str(self.binding["authentication_key_uid"]))
            self.assertNotIn("context_generation_uid",scope_factors)
            self.assertEqual(live["valid_until"], receipt.lease_expires_at)
            aged = scope.runtime_metadata.presence(runtime_uid, 1, now+timedelta(seconds=31))
            self.assertEqual((aged["connection"], aged["operational_state"]["value"]), ("connected", "unknown"))
            almost = scope.runtime_metadata.presence(runtime_uid, 1, receipt.lease_expires_at-timedelta(microseconds=1))
            self.assertEqual(almost["connection"], "connected")
            self.assertFalse(almost["missed_heartbeat_diagnostic"])
            expired = scope.runtime_metadata.presence(runtime_uid, 1, receipt.lease_expires_at)
            self.assertEqual(expired["connection"], "session_expired")
            self.assertTrue(expired["missed_heartbeat_diagnostic"])
            self.assertEqual(scope.runtime_metadata.presence(runtime_uid, 2, now)["connection"], "disconnected")
            self.assertEqual(len(scope.runtime_observations.history(runtime_uid, now, None)["items"]), 1)
            self.assertEqual(len(scope.runtime_integrations.history(runtime_uid, None)["items"]), 1)
            public = {"presence":scope.runtime_metadata.presence(runtime_uid, 1, now),
                      "observations":scope.runtime_observations.history(runtime_uid, now, None)}
            self.assertNotIn(issued.nonce, json.dumps(public, default=str))
            self.assertIsNone(scope.runtime_observations.history(runtime_uid, now, uuid4()))
        self.assertIsNone(issue(first).nonce)
        with self.assertRaises(RuntimeProofError):
            signed(first, issued)
        recover = recovery(first, 1)
        result = signed(recover, issue(recover))
        self.assertEqual(result.outcome.value, "accepted")
        self.assertEqual(result.receipt, receipt)

        second = body(2, 1)
        delayed = issue(second)
        recover = recovery(second, 1)
        not_accepted = signed(recover, issue(recover))
        self.assertEqual(not_accepted.outcome.value, "not_accepted")
        with self.assertRaises(RuntimeProofError):
            signed(second, delayed)
        self.assertIsNone(issue(second).nonce)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_presence_challenges")), 0)
            self.assertEqual(db.execute(text(
                "SELECT closed_intent_number, sequence, current_lease_expires_at FROM runtime_session_presence"
            )).one(), (2, 1, receipt.lease_expires_at))
            self.assertEqual(db.scalar(text("SELECT lease_expires_at FROM runtime_sessions")), session.lease_expires_at)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_observations")), 1)
            self.assertEqual(db.scalar(text("SELECT snapshot->>'sample_uid' FROM runtime_observations")),
                             str(first["sample_uid"]))

    def test_current_projection_backfill_preserves_original_session(self):
        """A populated Pass 3 upgrade creates no new Session or lease authority."""
        op, secret = uuid4(), b"v" * 32
        result = self.settle(self.sign(self.issue(op, secret), secret))
        uid = result.session.uid
        digest = sha256(secret).digest()

        with self.test_runtime.open() as scope, scope.transactions.transaction(read_only=True):
            public = scope.runtime_presence.current(uid, lock=False, include_verifier=False)
            private = scope.runtime_presence.current(uid, lock=False, include_verifier=True)
            self.assertIsNone(public.execution_verifier)
            self.assertEqual(private.execution_verifier, digest)
            self.assertNotEqual(public.uid, uid)
            self.assertIsNone(public.integration_uid)
            self.assertEqual(public.current_lease_expires_at, result.session.lease_expires_at)

        with self.connection() as db:
            def original():
                return db.scalar(text("SELECT row_to_json(s)::text FROM runtime_sessions s WHERE s.uid=:uid"),
                                 {"uid": uid})

            original_receipt = original()
            # Simulate an upgrade from a genuine pre-projection database. Only
            # this disposable administrator removes the new row to navigate down.
            db.execute(text("DELETE FROM runtime_session_presence WHERE session_uid=:uid"), {"uid": uid})
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = db
            command.downgrade(config, "20261202_09")
            command.upgrade(config, "head")
            self.assertEqual(original(), original_receipt)

        with self.test_runtime.open() as scope, scope.transactions.transaction(read_only=True):
            backed = scope.runtime_presence.current(uid, lock=False, include_verifier=True)
            self.assertEqual(backed.uid.version, 4)
            self.assertNotEqual(backed.uid, public.uid)
            self.assertIsNone(backed.integration_uid)
            self.assertEqual(backed.fence, public.fence)
            self.assertEqual(backed.current_lease_expires_at, public.current_lease_expires_at)
            self.assertEqual(backed.execution_verifier, digest)
            self.assertEqual((backed.sequence, backed.closed_intent_number), (0, 0))

    def test_terminated_session_redacts_current_but_not_original_recovery_verifier(self):
        """Closure retires the projection verifier in the same restricted-role transaction."""
        op, secret = uuid4(), b"q" * 32
        result = self.settle(self.sign(self.issue(op, secret), secret))
        uid = result.session.uid
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            now = scope.runtime_sessions.now()
            self.assertTrue(scope.runtime_sessions.terminate(uid, now, "replacement"))
            closed = scope.runtime_presence.current(uid, lock=False, include_verifier=True)
            self.assertIsNone(closed.execution_verifier)
            self.assertEqual(closed.current_lease_expires_at, result.session.lease_expires_at)
        with self.connection() as db:
            self.assertIsNone(db.scalar(text(
                "SELECT execution_verifier FROM runtime_session_presence WHERE session_uid=:uid"
            ), {"uid": uid}))
            self.assertEqual(db.scalar(text(
                "SELECT execution_verifier FROM runtime_authentication_operations WHERE uid=:uid"
            ), {"uid": op}), sha256(secret).digest())

    def test_expired_pending_proposal_recovers_a_durable_terminal_status(self):
        """A blocked then expired operation cannot stay pending or be silently retried."""
        op, secret = uuid4(), b"e" * 32
        old = self.issue(op, secret)
        receipt = self.issue(op, secret, RuntimeProofPurpose.OPERATION_RECOVERY)
        with self.connection() as db:
            db.execute(text("""UPDATE runtime_authentication_operations
                SET created_at=clock_timestamp()-interval '2 minutes',
                    proposal_expires_at=clock_timestamp()-interval '1 minute',
                    recovery_expires_at=clock_timestamp()+interval '1 hour'
                WHERE uid=:uid"""), {"uid": op})
        result = self.settle(self.sign(receipt, secret))
        self.assertEqual(result.outcome, RuntimeOperationOutcome.EXPIRED)
        self.assertIsNone(result.session)
        with self.assertRaises(RuntimeProofError):
            self.settle(self.sign(old, secret))
        recovery = self.issue(op, secret, RuntimeProofPurpose.OPERATION_RECOVERY)
        self.assertEqual(self.settle(self.sign(recovery, secret)), result)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")), 0)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 0)
            self.assertTrue(db.scalar(text(
                "SELECT invalidated_at IS NOT NULL FROM runtime_authentication_challenges WHERE uid=:uid"
            ), {"uid": old.challenge_uid}))

    def test_finite_retention_redacts_verifiers_but_preserves_signed_history_tombstone(self):
        """Exercise the real runtime-role cleanup and irreversible PostgreSQL guards."""
        from src.backend.domain.runtime_operation import RuntimeChallenge
        from src.backend.infrastructure.database.repositories.runtime_sessions import SqlRuntimeSessionStore
        op, secret = uuid4(), b"r" * 32
        boundary = datetime.now(UTC) + timedelta(seconds=5)
        original_add = SqlRuntimeSessionStore.add_operation

        def use_short_fixture_window(repository, value):
            return original_add(repository, replace(value, recovery_expires_at=boundary))

        with patch.object(SqlRuntimeSessionStore, "add_operation", use_short_fixture_window):
            issued = self.issue(op, secret)
        created = self.settle(self.sign(issued, secret)).session
        expired_challenge, hash_bytes = uuid4(), b"n" * 32
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            original = scope.runtime_sessions.operation(op, lock=False)
            now = scope.runtime_sessions.now()
            scope.runtime_sessions.add_challenge(RuntimeChallenge(
                expired_challenge, op, original.binding, self.epoch, RuntimeProofPurpose.OPERATION_RECOVERY,
                hash_bytes, now - timedelta(seconds=2), now - timedelta(seconds=1),
            ))
            scope.runtime_sessions.redact_expired_verifiers()
        with self.connection() as db:
            self.assertIsNotNone(db.scalar(text(
                "SELECT execution_verifier FROM runtime_authentication_operations WHERE uid=:uid"
            ), {"uid": op}))
            self.assertEqual(db.execute(text("""SELECT nonce_verifier, invalidated_at IS NOT NULL
                FROM runtime_authentication_challenges WHERE uid=:uid"""), {"uid": expired_challenge}).one(), (None, True))
        with self.assertRaises(DBAPIError), self.test_runtime.engine.begin() as connection:
            connection.execute(text("UPDATE runtime_authentication_operations SET execution_verifier=NULL WHERE uid=:uid"),
                               {"uid": op})
        sleep(max(0, (boundary - datetime.now(UTC)).total_seconds()) + .05)
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            scope.runtime_sessions.redact_expired_verifiers()
            scope.runtime_sessions.redact_expired_verifiers()
            original = scope.runtime_sessions.operation(op, lock=False)
            self.assertIsNone(original.execution_verifier)
            self.assertEqual(original.result_session_uid, created.uid)
            self.assertEqual(original.outcome, RuntimeOperationOutcome.COMMITTED)
        with self.assertRaises(DBAPIError), self.connection() as db:
            db.execute(text("""UPDATE runtime_authentication_operations SET execution_verifier=:hash
                WHERE uid=:uid"""), {"hash": hash_bytes, "uid": op})
        with self.assertRaises(DBAPIError), self.connection() as db:
            db.execute(text("""UPDATE runtime_authentication_challenges SET nonce_verifier=:hash
                WHERE uid=:uid"""), {"hash": hash_bytes, "uid": expired_challenge})
        archived = self.issue(op, secret, RuntimeProofPurpose.OPERATION_RECOVERY)
        self.assertIsNone(archived.result_session_uid)
        _, wire = self.sign(archived, secret)
        with TestClient(create_runtime_app(self.test_runtime, self.control, self.origin),
                        base_url="https://127.0.0.1") as client:
            fields = {key.decode(): value.decode() for key, value in wire.headers}
            result = client.post(wire.raw_target.decode(), headers=fields, content=wire.body)
            self.assertEqual((result.status_code, result.json()), (410, {"code": "runtime_result_retention_elapsed"}))
            replay = client.post(wire.raw_target.decode(), headers=fields, content=wire.body)
            self.assertEqual(replay.status_code, 401)
        with self.assertRaises(RuntimeProofError):
            self.issue(op, b"x" * 32)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")), 1)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 1)

    def test_create_resamples_proof_expiry_after_real_registry_lock_wait(self):
        """A valid, already verified signature cannot acquire a lease after waiting past expiry."""
        from src.backend.infrastructure.database.repositories.runtime_sessions import SqlRuntimeSessionStore
        secret = b"w" * 32
        fake_issue_time = datetime.now(UTC) - timedelta(seconds=56)
        with patch.object(SqlRuntimeSessionStore, "now", return_value=fake_issue_time):
            challenge = self.issue(uuid4(), secret)
        deadline = datetime.fromtimestamp(challenge.expires_at, UTC)
        data, wire = self.sign(challenge, secret)
        proof = RuntimeSignatureVerifier(self.origin).verify(
            wire, key_id=str(data.authentication_key_uid), public_spki=self.der, needs_execution_secret=True,
        )

        def waiting():
            with self.test_runtime.open() as scope:
                return self.service(scope).settle(data, proof, verified_public_spki=self.der)

        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.test_runtime.open() as blocker, blocker.transactions.transaction():
                blocker.registry.serialize()
                pending = executor.submit(waiting)
                observation = monotonic() + 2
                while monotonic() < observation:
                    with self.connection() as db:
                        if db.scalar(text("""SELECT EXISTS (SELECT 1 FROM pg_locks
                          WHERE locktype='advisory' AND NOT granted
                          AND database=(SELECT oid FROM pg_database WHERE datname=current_database()))""")):
                            break
                    sleep(.02)
                else:
                    self.fail("Fixture did not observe the real advisory-lock waiter")
                sleep(max(0, (deadline - datetime.now(UTC)).total_seconds()) + .05)
            with self.assertRaises(RuntimeProofError):
                pending.result(timeout=5)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")), 0)
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 0)
            self.assertIsNone(db.scalar(text("SELECT consumed_at FROM runtime_authentication_challenges")))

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

    def _approve_fixture_replacement(self, op, challenge, secret):
        """Exercise exact approval with a synthetic consumed grant in the disposable database."""
        # Seed a disposable, synthetic consumed Owner grant; exercise the real
        # proposal/final-CAS logic without interactive Owner verification.
        grant = uuid4()
        with self.connection() as db:
            session_uid = db.scalar(text("SELECT uid FROM owner_sessions WHERE owner_uid=:owner"),
                                    {"owner": self.owner_uid})
            values = dict(session=session_uid or uuid4(), grant=grant, owner=self.owner_uid,
                          operation=uuid4(), verifier=b"s" * 32)
            if session_uid is None:
                db.execute(text("""INSERT INTO owner_sessions(uid,owner_uid,authority_epoch,verifier,
                                 created_at,last_activity_at) VALUES (:session,:owner,1,:verifier,
                                 statement_timestamp(),statement_timestamp())"""), values)
            session_uid = values["session"]
            db.execute(text("""INSERT INTO owner_grants(uid,operation_uid,session_uid,epoch,method,path,
                body_digest,challenge,issued_at,expires_at,attempted_at,verified_at,claimed_at,outcome)
                VALUES (:grant,:operation,:session,1,'POST','/synthetic',:verifier,:verifier,
                statement_timestamp(),statement_timestamp()+interval '2 minutes',
                statement_timestamp(),statement_timestamp(),statement_timestamp(),'succeeded')"""), values)
        fence = Mock()
        fence.prepare_final.return_value = self.control.value
        fence.receipt = SimpleNamespace(principal=SimpleNamespace(session_uid=session_uid), grant_uid=grant)
        with self.test_runtime.open() as scope:
            service = self.service(scope)
            proposal = self.sign(challenge, secret)[0].proposal
            with self.assertRaises(RuntimeSessionConflictError):
                service.approve(op, proposal.model_copy(update={"proposed_session_uid": uuid4()}), fence)
            service.approve(op, proposal, fence)
        fence.record_success.assert_called_once_with(op)


    def test_replacement_requires_exact_signed_mode_then_swaps_the_approved_slot_once(self):
        """Prove preparation, exact approval and recovery without replacing old authority early."""
        old_op, old_secret = uuid4(), b"a" * 32
        old = self.settle(self.sign(self.issue(old_op, old_secret), old_secret)).session
        op, secret = uuid4(), b"b" * 32
        prepare = RuntimeProofPurpose.SESSION_REPLACEMENT_PROPOSAL
        activate = RuntimeProofPurpose.SESSION_REPLACE
        challenge = self.issue(op, secret, prepare, old.uid)
        with TestClient(create_runtime_app(self.test_runtime, self.control, self.origin),
                        base_url="https://127.0.0.1") as client:
            for wrong in (None, "create", "replace"):
                _, wire = self.sign(challenge, secret, extra={"mode": wrong})
                reply = client.post(wire.raw_target.decode(), content=wire.body,
                                    headers={k.decode(): v.decode() for k, v in wire.headers})
                self.assertEqual(reply.status_code, 422)
            _, wire = self.sign(challenge, secret)
            reply = client.post(wire.raw_target.decode(), content=wire.body,
                                headers={k.decode(): v.decode() for k, v in wire.headers})
            self.assertEqual(reply.status_code, 202)
            payload = reply.json()
            self.assertEqual(payload["proposal_operation_uid"], str(op))
            self.assertEqual(payload["proposal"]["expected_session_uid"], str(old.uid))
            self.assertEqual(payload["proposal"]["proposed_session_uid"], str(challenge.proposed_session_uid))
            self.assertIsNone(payload["session"])
            self.assertFalse(payload["current"])
            self.assertNotIn("execution_verifier", reply.text)
        with self.assertRaises(RuntimeProofError):
            self.issue(op, secret, activate, old.uid)
        self.assertTrue(self.settle(self.sign(
            self.issue(old_op, old_secret, RuntimeProofPurpose.SESSION_INSPECT, old.uid), old_secret,
        )).current)

        self._approve_fixture_replacement(op, challenge, secret)

        with self.assertRaises(RuntimeProofError):
            self.settle(self.sign(self.issue(op,secret,activate,old.uid), b"x" * 32))
        armed = self.sign(self.issue(op,secret,activate,old.uid),secret)
        result = self.settle(armed)
        self.assertEqual(result.session.uid, challenge.proposed_session_uid)
        self.assertEqual(result.session.fence.counter, old.fence.counter + 1)
        with self.assertRaises(RuntimeProofError):
            self.settle(armed)
        recovered = self.settle(self.sign(self.issue(op,secret,RuntimeProofPurpose.OPERATION_RECOVERY),secret))
        self.assertEqual(recovered,result)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions WHERE terminated_at IS NULL")),1)
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions WHERE uid=:uid"),
                                       {"uid":old.uid}),"replacement")

    def test_metadata_observes_exact_current_lease_and_public_proposal_without_verifier(self):
        uid, secret = uuid4(),b"x"*32
        self.settle(self.sign(self.issue(uid,secret),secret))
        fence = Mock()
        fence.prepare_final.return_value = self.control.value
        with self.test_runtime.open() as scope:
            metadata = RuntimeMetadata(scope.runtime_metadata,scope.runtime_enrollment,scope.registry,scope.transactions)
            view = metadata.authentication(self.binding["runtime_uid"],fence)
            self.assertTrue(view.sessions[0].current)
            result = metadata.operation(uid,fence)
            self.assertEqual(result.uid,uid)
            self.assertEqual(result.proposal.proposed_fence.counter,1)
            self.assertNotIn("verifier",view.model_dump_json())
        self._revoke_authority(self.binding["machine_certificate_uid"],certificate=True)
        with self.test_runtime.open() as scope:
            metadata = RuntimeMetadata(scope.runtime_metadata,scope.runtime_enrollment,scope.registry,scope.transactions)
            view = metadata.authentication(self.binding["runtime_uid"],fence)
            self.assertFalse(view.sessions[0].current)
            self.assertEqual(view.sessions[0].termination_reason,"certificate_revoked")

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

    def _registry_change(self, *, target, action, fail_audit=False):
        """Use the runtime role, real transactions and a synthetic inherited Owner fence."""
        fence = Mock()
        fence.receipt.principal.authority_epoch = self.epoch
        fence.receipt.principal.owner_uid = self.owner_uid
        fence.receipt.principal.session_uid = uuid4()
        fence.receipt.operation.uid = uuid4()
        if fail_audit:
            fence.record_success.side_effect = PersistenceError()
        with self.test_runtime.open() as scope:
            registry = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
            return getattr(registry, "change_" + target)(LifecycleChange(
                uid=self.binding[target + "_uid"], action=action,
            ), fence)

    def test_runtime_suspension_rolls_back_with_audit_and_never_resumes_old_session(self):
        draining = self._seed_draining()
        active = self.settle(self.sign(self.issue(uuid4(), b"a"*32), b"a"*32))
        pending = self.issue(uuid4(), b"b"*32)
        with self.assertRaises(PersistenceError):
            self._registry_change(target="runtime", action=LifecycleAction.SUSPEND, fail_audit=True)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT status FROM agent_runtimes")), "active")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 1)
            self.assertIsNone(db.scalar(text("SELECT terminated_at FROM runtime_sessions")))
        self._registry_change(target="runtime", action=LifecycleAction.SUSPEND)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 2)
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")), "runtime_suspended")
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "active")
            self.assertEqual(db.scalar(text("SELECT outcome FROM runtime_authentication_operations WHERE uid=:uid"),
                                       {"uid":pending.operation_uid}), "revoked")
        with self.assertRaises(RuntimeProofError):
            self.issue(uuid4(), b"z"*32)
        restored = self._registry_change(target="runtime", action=LifecycleAction.REACTIVATE)
        self.assertIs(restored.status, RuntimeStatus.ACTIVE)
        with self.assertRaises(RuntimeProofError):
            self.settle(self.sign(pending, b"b"*32))
        new = self.settle(self.sign(self.issue(uuid4(), b"c"*32), b"c"*32))
        self.assertNotEqual(new, active)
        with self.connection() as db:
            rows = db.execute(text("SELECT fence_counter, terminated_at IS NULL FROM runtime_sessions ORDER BY 1")).all()
            self.assertEqual(rows, [(1, False), (3, True)])
            self.assertEqual(self._read_mode(db), draining)

    def test_enrolled_association_cannot_be_reassigned_and_exact_close_revokes_authority(self):
        self.settle(self.sign(self.issue(uuid4(), b"a"*32), b"a"*32))
        destination = uuid4()
        with self.connection() as db:
            db.execute(text("""INSERT INTO machines(uid,name,description,status,operating_system,registered_at)
                VALUES (:uid,'Destination','','active','',clock_timestamp())"""), {"uid":destination})
        fence = Mock()
        target = RegistryTarget(uid=self.binding["runtime_uid"])
        current = self.binding["association_uid"]
        with self.test_runtime.open() as scope:
            service = RegistryService(scope.registry, scope.owner_audit, scope.transactions)
            with self.assertRaises(RegistryConflictError):
                service.change_association(target, AssociateMachine(machine_uid=destination, expected_uid=current), fence)
            service.change_association(target, CloseAssociation(expected_uid=current), fence)
            service.change_association(target, AssociateMachine(machine_uid=destination), fence)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT status FROM agent_runtimes")), "pending_enrollment")
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "revoked")
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")), "association_closed")
            self.assertEqual(db.execute(text("""
                SELECT machine_uid, close_reason FROM runtime_machine_associations ORDER BY started_at
            """)).all(), [(self.binding["machine_uid"], "explicit"), (destination, None)])

    def _revoke_authority(self, uid, *, certificate):
        """Exercise the inherited Owner operation against the regular SQL role."""
        fence = Mock()
        fence.prepare_final.return_value = self.control.value
        with self.test_runtime.open() as scope:
            enrollment = RuntimeEnrollment(scope.runtime_enrollment, scope.runtime_sessions, scope.registry,
                scope.owner_security, self.control, scope.owner_audit, scope.transactions)
            enrollment.revoke_public_authority(uid, machine_certificate=certificate, fence=fence)
        fence.record_success.assert_called_once_with(uid)

    def test_leaf_revocation_does_not_revoke_alternate_certificate_or_rebind_original_session(self):
        secret = b"a"*32
        operation = uuid4()
        self.settle(self.sign(self.issue(operation, secret), secret))
        previous = self.binding["machine_certificate_uid"]
        alternative = uuid4()
        with self.connection() as db:
            db.execute(text("""
                INSERT INTO machine_certificates
                    (uid,machine_uid,fingerprint,issuer_fingerprint,public_key_fingerprint,serial,
                     authority_epoch,state,not_before,not_after,registered_at,observed_at,activated_at)
                SELECT :alternative,machine_uid,repeat('d',64),issuer_fingerprint,repeat('e',64),'ab',
                       authority_epoch,state,not_before,not_after,registered_at,observed_at,activated_at
                FROM machine_certificates WHERE uid=:previous
                """), {"alternative":alternative,"previous":previous})
        self._revoke_authority(previous, certificate=True)
        with self.assertRaises(RuntimeSessionConflictError):
            self._revoke_authority(previous, certificate=True)
        with self.assertRaises(RuntimeProofError):
            self.issue(operation, secret, RuntimeProofPurpose.OPERATION_RECOVERY)
        self.binding["machine_certificate_uid"] = alternative
        self.certificate = "d"*64
        with self.assertRaises(RuntimeProofError):
            self.issue(operation, secret, RuntimeProofPurpose.OPERATION_RECOVERY)
        self.settle(self.sign(self.issue(uuid4(), b"b"*32), b"b"*32))
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "active")
            self.assertEqual(db.execute(text("""
                SELECT machine_certificate_uid, termination_reason, fence_counter
                FROM runtime_sessions ORDER BY fence_counter
                """)).all(), [(previous, "certificate_revoked", 1), (alternative, None, 3)])
            self.assertIsNone(db.scalar(text("SELECT network_revocation_observed_at FROM machine_certificates WHERE uid=:uid"),
                                        {"uid":previous}))

    def test_exact_active_key_revocation_retires_lease_and_returns_runtime_to_pending(self):
        secret = b"a"*32
        self.settle(self.sign(self.issue(uuid4(), secret), secret))
        self._revoke_authority(self.binding["authentication_key_uid"], certificate=False)
        with self.assertRaises(RuntimeProofError):
            self.issue(uuid4(), secret)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT status FROM agent_runtimes")), "pending_enrollment")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 2)
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "revoked")
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")), "key_revoked")
            self.assertEqual(db.scalar(text("SELECT state FROM machine_certificates")), "active")

    def test_machine_suspension_retains_history_and_retirement_revokes_and_closes(self):
        secret = b"a"*32
        self.settle(self.sign(self.issue(uuid4(), secret), secret))
        self._registry_change(target="machine", action=LifecycleAction.SUSPEND)
        with self.connection() as db:
            self.assertIsNone(db.scalar(text("SELECT ended_at FROM runtime_machine_associations")))
            self.assertEqual(db.scalar(text("SELECT state FROM machine_certificates")), "active")
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "active")
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")), "machine_suspended")
        with self.assertRaises(RuntimeProofError):
            self.issue(uuid4(), b"b"*32)
        self._registry_change(target="machine", action=LifecycleAction.RETIRE)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT close_reason FROM runtime_machine_associations")), "machine_retired")
            self.assertEqual(db.scalar(text("SELECT status FROM agent_runtimes")), "pending_enrollment")
            self.assertEqual(db.scalar(text("SELECT state FROM machine_certificates")), "revoked")
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "revoked")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")), 3)

    def _destination(self, machine=None):
        """Use a disposable second certificate, optionally on the existing Machine."""
        if machine is None:
            machine = uuid4()
            with self.connection() as db:
                db.execute(text("""INSERT INTO machines(uid,name,description,status,operating_system,registered_at)
                    VALUES (:uid,'Destination','','active','',clock_timestamp())"""), {"uid":machine})
        uid, fp = uuid4(), "d"*64
        with self.connection() as db:
            db.execute(text("""
                INSERT INTO machine_certificates
                    (uid,machine_uid,fingerprint,issuer_fingerprint,public_key_fingerprint,serial,authority_epoch,
                     state,not_before,not_after,registered_at,observed_at,activated_at)
                VALUES (:uid,:machine,:fp,repeat('b',64),repeat('e',64),'ab',1,'active',
                        clock_timestamp()-interval '1 minute',clock_timestamp()+interval '20 minutes',
                        statement_timestamp(),statement_timestamp(),statement_timestamp())
                """), {"uid":uid,"machine":machine,"fp":fp})
        return machine, uid, fp

    def _enrollment_service(self, scope):
        """Reuse the exact Runtime-role worker and protected control fixture."""
        return RuntimeEnrollment(scope.runtime_enrollment, scope.runtime_sessions, scope.registry,
            scope.owner_security, self.control, scope.owner_audit, scope.transactions)

    def _transition_fence(self):
        """Provide synthetic approval without invoking a real authenticator."""
        fence = Mock()
        fence.prepare_final.return_value = self.control.value
        fence.receipt.operation.uid = uuid4()
        return fence

    def _plan(self, kind, machine, certificate, *, key_status="active", interval_open=True):
        """Build the same exact observed source shape used by the Owner endpoint."""
        return PrepareTransition(
            runtime_uid=self.binding["runtime_uid"],kind=kind,machine_uid=machine,machine_certificate_uid=certificate,
            source_key_uid=self.binding["authentication_key_uid"] if key_status else None,source_key_state=key_status,
            source_association_uid=self.binding["association_uid"] if interval_open is not None else None,
            source_association_open=interval_open,reason="Fixture observed destination",
        )

    def _post_candidate(self, client, route, body, certificate, headers=None):
        """Represent the separately tested TLS listener's trusted public leaf witness."""
        values = {"Content-Type":"application/json","Lighthouse-Machine-Certificate":certificate}
        if headers is not None:
            values.update(headers)
            return client.post(route,content=body,headers=values)
        return client.post(route,json=body,headers=values)

    def _candidate_wire(self, client, query, purpose, private, fp, leaf):
        """Obtain a fresh challenge and sign original proof bytes with the candidate key."""
        challenge = self._post_candidate(client,"/runtime/v1/challenges",query | {"purpose":purpose},leaf)
        self.assertEqual(challenge.status_code,200,challenge.text)
        data = challenge.json()
        route = ("/runtime/v1/operations/recover" if purpose=="operation_recovery"
                 else "/runtime/v1/enrollments/complete")
        fields = {k:v for k,v in data.items() if k not in ("issued_at","expires_at","nonce")}
        raw = json.dumps(fields,separators=(",",":")).encode()
        msg = SimpleNamespace(url=self.origin+route,method="POST",headers={
            "Content-Type":"application/json","Lighthouse-Runtime":fields["runtime_uid"],
            "Lighthouse-Machine-Certificate":leaf,
        })
        signer = HTTPMessageSigner(signature_algorithm=ALGORITHM,
            key_resolver=MappingKeyResolver(private_keys={fp:private},public_keys={}))
        signer.sign(msg,key_id=fp,body=raw,label="runtime",tag=TAG,nonce=data["nonce"],
            created=datetime.fromtimestamp(data["issued_at"],UTC),expires=datetime.fromtimestamp(data["expires_at"],UTC),
            covered_component_ids=("@method","@authority","@target-uri","content-type","content-digest",
                                   "lighthouse-runtime","lighthouse-machine-certificate"))
        return route, raw, msg.headers

    def _upload_transition(self, client, command, leaf):
        """Prepare an exact one-use transfer and register a fresh non-authoritative key."""
        with self.test_runtime.open() as scope:
            service = self._enrollment_service(scope)
            auth = service.prepare_transition(command,self._transition_fence())
            with self.assertRaises(RuntimeSessionConflictError):
                service.change_transition(auth.transition_uid,activate=True,fence=self._transition_fence())
        private = ec.generate_private_key(ec.SECP256R1())
        spki = private.public_key().public_bytes(
            serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        fingerprint = sha256(spki).hexdigest()
        public = auth.model_dump(mode="json",exclude={"uid","credential","expires_at"}) | {
            "operation_uid":str(uuid4()),"authority_epoch":self.epoch,"audience":self.audience,
        }
        upload = public | {
            "authorization_uid":str(auth.uid),"credential":auth.credential,
            "public_spki":base64.b64encode(spki).decode(),
        }
        self.assertEqual(self._post_candidate(
            client,"/runtime/v1/enrollments",upload,"f"*64,
        ).status_code,401)
        response = self._post_candidate(client,"/runtime/v1/enrollments",upload,leaf)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["state"],"candidate")
        self.assertEqual(self._post_candidate(
            client,"/runtime/v1/enrollments",upload | {"operation_uid":str(uuid4())},leaf,
        ).status_code,401)
        return auth, private, fingerprint, public | {"fingerprint":fingerprint}


    def _prove_transition(self, client, query, private, fp, leaf):
        """Prove a candidate once and show the proof never activates it."""
        route, raw, headers = self._candidate_wire(client,query,"transition_proof",private,fp,leaf)
        response = self._post_candidate(client,route,raw,leaf,headers)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["state"],"candidate")
        self.assertEqual(response.json()["transition_state"],"proven")
        self.assertIsNone(response.json()["outcome"])
        self.assertEqual(self._post_candidate(client,route,raw,leaf,headers).status_code,401)
        return response.json()

    def _settle_transition(self, uid, *, activate=True, audit_failure=False):
        """Apply a fresh Owner action with a failure injection at atomic receipt time."""
        fence = self._transition_fence()
        if audit_failure:
            fence.record_success.side_effect = PersistenceError()
        with self.test_runtime.open() as scope:
            result = self._enrollment_service(scope).change_transition(uid,activate=activate,fence=fence)
        fence.record_success.assert_called_once_with(uid)
        return result

    def test_cross_machine_proof_never_creates_an_open_destination_before_atomic_activation(self):
        secret = b"a"*32
        self.settle(self.sign(self.issue(uuid4(), secret), secret))
        source = self.binding["association_uid"]
        machine, cert, leaf = self._destination()
        command = self._plan("migrate",machine,cert)
        with TestClient(create_runtime_app(self.test_runtime,self.control,self.origin),base_url="https://127.0.0.1") as client:
            auth, private, fingerprint, query = self._upload_transition(client,command,leaf)
            self.assertEqual(self._post_candidate(client,"/runtime/v1/challenges",
                query | {"association_uid":str(uuid4()),"purpose":"transition_proof"},leaf).status_code,401)
            candidate = self._prove_transition(client,query,private,fingerprint,leaf)
            route, raw, headers = self._candidate_wire(client,query,"operation_recovery",private,fingerprint,leaf)
            pending = self._post_candidate(client,route,raw,leaf,headers)
            self.assertEqual(pending.status_code,202)
            self.assertEqual(pending.json()["transition_state"],"proven")
            with self.assertRaises(PersistenceError):
                self._settle_transition(auth.transition_uid,audit_failure=True)
            with self.connection() as db:
                self.assertEqual(db.scalar(text("SELECT uid FROM runtime_machine_associations WHERE ended_at IS NULL")),source)
                self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions WHERE terminated_at IS NULL")),1)
                self.assertEqual(db.scalar(text("SELECT state FROM runtime_key_transitions")),"proven")
            result = self._settle_transition(auth.transition_uid)
            self.assertEqual(result.state.value,"activated")
            self.assertNotEqual(result.result_association_uid,source)
            route, raw, headers = self._candidate_wire(client,query,"operation_recovery",private,fingerprint,leaf)
            response = self._post_candidate(client,route,raw,leaf,headers)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()["authentication_key_uid"],candidate["authentication_key_uid"])
            self.assertEqual(response.json()["outcome"],"committed")
        with self.connection() as db:
            self.assertEqual(db.execute(text("""
                SELECT uid,machine_uid,close_reason FROM runtime_machine_associations ORDER BY started_at
                """)).all(),[(source,self.binding["machine_uid"],"reassigned"),(result.result_association_uid,machine,None)])
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),1)
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")),"key_transition")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),2)
            self.assertEqual(str(db.scalar(text("SELECT uid FROM runtime_authentication_keys WHERE state='active'"))),
                             candidate["authentication_key_uid"])
        with self.assertRaises(RuntimeProofError):
            self.issue(uuid4(),b"b"*32)

    def test_same_machine_rotation_preserves_association_and_cancellation_retires_candidate(self):
        machine = self.binding["machine_uid"]
        cert, leaf = self.binding["machine_certificate_uid"], self.certificate
        plan = self._plan("rotate",machine,cert)
        with TestClient(create_runtime_app(self.test_runtime,self.control,self.origin),base_url="https://127.0.0.1") as client:
            auth, private, fp, query = self._upload_transition(client,plan,leaf)
            self._prove_transition(client,query,private,fp,leaf)
            cancelled = self._settle_transition(auth.transition_uid,activate=False)
            self.assertEqual(cancelled.state.value,"cancelled")
            self.assertEqual(self._post_candidate(client,"/runtime/v1/challenges",
                query | {"purpose":"operation_recovery"},leaf).status_code,401)
            auth, private, fp, query = self._upload_transition(client,plan,leaf)
            self._prove_transition(client,query,private,fp,leaf)
            rotated = self._settle_transition(auth.transition_uid)
            self.assertEqual(rotated.result_association_uid,self.binding["association_uid"])
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_machine_associations")),1)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_authentication_keys WHERE state='revoked'")),2)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),0)

    def test_forced_migration_does_not_require_the_retired_source_and_cannot_bypass_suspension(self):
        self._registry_change(target="machine",action=LifecycleAction.RETIRE)
        machine, cert, leaf = self._destination()
        command = self._plan("force_migrate",machine,cert,key_status="revoked",interval_open=False)
        with self.test_runtime.open() as scope, self.assertRaises(RuntimeSessionConflictError):
            self._enrollment_service(scope).prepare_transition(
                self._plan("force_migrate",machine,cert,key_status="active",interval_open=True),
                self._transition_fence(),
            )
        self._registry_change(target="runtime",action=LifecycleAction.SUSPEND)
        with self.test_runtime.open() as scope, self.assertRaises(RuntimeSessionConflictError):
            self._enrollment_service(scope).prepare_transition(command,self._transition_fence())
        self._registry_change(target="runtime",action=LifecycleAction.REACTIVATE)
        with TestClient(create_runtime_app(self.test_runtime,self.control,self.origin),base_url="https://127.0.0.1") as client:
            auth, private, fp, query = self._upload_transition(client,command,leaf)
            self._prove_transition(client,query,private,fp,leaf)
            settled = self._settle_transition(auth.transition_uid)
        self.assertEqual(settled.state.value,"activated")
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT machine_uid FROM runtime_machine_associations WHERE ended_at IS NULL")),
                             machine)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")),0)


    def test_transition_expired_after_prepare_fences_candidate_and_preserves_source(self):
        plan = self._plan("rotate",self.binding["machine_uid"],self.binding["machine_certificate_uid"])
        with TestClient(create_runtime_app(self.test_runtime,self.control,self.origin),base_url="https://127.0.0.1") as client:
            auth, private, fp, query = self._upload_transition(client,plan,self.certificate)
            self._prove_transition(client,query,private,fp,self.certificate)
        # Fixture-only administration shortens the clock window without granting
        # production SQL authority to edit historical intent.
        with self.connection() as db:
            db.execute(text("""
                UPDATE runtime_key_transitions SET expires_at=greatest(
                    proven_at+interval '1 microsecond',clock_timestamp()-interval '1 microsecond'
                ) WHERE uid=:uid
                """), {"uid":auth.transition_uid})
        expired = self._settle_transition(auth.transition_uid)
        self.assertEqual(expired.state.value,"expired")
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT uid FROM runtime_authentication_keys WHERE state='active'")),
                             self.binding["authentication_key_uid"])
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys WHERE uid=:uid"),
                                       {"uid":expired.candidate_key_uid}),"revoked")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),0)
            self.assertEqual(db.scalar(text("SELECT outcome FROM runtime_authentication_operations")),"expired")

    def _inventory(self, scope, operation, restore=None):
        """Snapshot public facts only after the inherited durable admission fence."""
        scope.owner_operator.serialize()
        guard = scope.owner_security.read_for_transition()
        scope.owner_security.admit_recovery(guard.installation_uid)
        scope.registry.serialize()
        now = scope.owner_sessions.now()
        binding = OperatorBinding(operation,guard.installation_uid,guard.owner_uid,1,2,guard.database,
                                  SecurityMode.RECOVERY_PENDING)
        expires = now+timedelta(minutes=2)
        scope.owner_operator.add(OperatorOperation(binding,OperatorCapability(b"v"*32,expires),now))
        # Only this repository-level fixture uses synthetic preverified state.
        # The separate HTTP restore fixture exercises genuine synthetic WebAuthn.
        scope.owner_operator.issue_registration(operation,b"r"*32,expires)
        scope.owner_operator.reserve_registration(operation,now)
        scope.owner_operator.save_candidate(operation,b"fixture",b"test-public-key",1,b"a"*32,expires)
        scope.owner_operator.reserve_assertion(operation,now)
        entries = scope.runtime_trust.entries()
        return RuntimeTrustInventory(guard.installation_uid,guard.owner_uid,guard.database,1,
            restore or operation,restore,operation,now,entries,(),scope.runtime_trust.pass4_capture(remaining=16_384-len(entries)))

    def test_recovery_without_restore_rejects_partial_inventory_then_retires_all_prior_authority(self):
        secret = b"a"*32
        self.settle(self.sign(self.issue(uuid4(),secret),secret))
        self.issue(uuid4(),b"b"*32)
        op = uuid4()
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            inventory = self._inventory(scope,op)
        encoded = inventory_bytes(inventory)
        checked,digest = parse_inventory(encoded)
        self.assertEqual(checked,inventory)
        self.assertNotIn(base64.b64encode(self.der),encoded)
        from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
        with self.test_runtime.open() as scope, self.assertRaises(OwnerRecoveryRequiredError):
            with scope.transactions.transaction():
                scope.owner_security.read_for_transition()
                scope.registry.serialize()
                scope.runtime_trust.reconcile(replace(inventory,entries=inventory.entries[:-1]),
                    epoch=2,operation_uid=op,digest=digest,now=scope.owner_sessions.now())
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            scope.owner_security.read_for_transition()
            scope.registry.serialize()
            now = scope.owner_sessions.now()
            result = scope.runtime_trust.reconcile(checked,epoch=2,operation_uid=op,digest=digest,now=now)
            self.assertEqual(result.missing_records,0)
            self.assertEqual(scope.runtime_trust.receipt(op),result)
            self.assertEqual(scope.runtime_trust.cutoff(2),now)
            self.assertEqual(scope.runtime_enrollment.certificate_generation_cutoff(2),now)
            self.assertTrue(scope.runtime_enrollment.fingerprint_retired("machine_public_key","c"*64))
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT status FROM agent_runtimes")),"suspended")
            self.assertEqual(db.scalar(text("SELECT fence_counter FROM agent_runtimes")),2)
            self.assertEqual(db.scalar(text("SELECT close_reason FROM runtime_machine_associations")),"recovery")
            self.assertEqual(db.scalar(text("SELECT termination_reason FROM runtime_sessions")),"owner_epoch_recovery")
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")),"revoked")
            self.assertEqual(db.scalar(text("SELECT state FROM machine_certificates")),"revoked")
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_credential_retirements")),4)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_authentication_operations WHERE outcome='revoked'")),1)
            self.assertEqual(db.scalar(text("SELECT mode FROM installation_security")),"recovery_pending")

    def test_restore_reconciliation_preserves_missing_public_denies_and_terminal_lifecycle(self):
        op, original = uuid4(), uuid4()
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            backup = self._inventory(scope,op,original)
        agent = next(v for v in backup.entries if v.kind is TrustKind.AGENT)
        absent = TrustEntry(TrustKind.RETIRED_KEY,uuid4(),"revoked","f"*64,1)
        current = replace(backup,entries=tuple(replace(v,state="retired") if v==agent else v
            for v in backup.entries)+(absent,),allowlist=("e"*64,))
        checked,digest = parse_inventory(inventory_bytes(current))
        with self.test_runtime.open() as scope, scope.transactions.transaction():
            scope.owner_security.read_for_transition()
            scope.registry.serialize()
            result = scope.runtime_trust.reconcile(checked,epoch=2,operation_uid=op,digest=digest,
                                                   now=scope.owner_sessions.now())
            self.assertEqual(result.missing_records,1)
            self.assertTrue(scope.runtime_enrollment.fingerprint_retired("runtime_key","f"*64))
            self.assertTrue(scope.runtime_enrollment.fingerprint_retired("machine_certificate","e"*64))
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT status FROM agents")),"retired")
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_authentication_keys")),1)
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_credential_retirements")),6)
            self.assertEqual(db.scalar(text("SELECT source_operation_uid FROM runtime_recovery_receipts")),original)
