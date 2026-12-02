"""Exercise bounded enrollment, public Machine admission and replay rejection in disposable PG."""

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
import os
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
import unittest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from http_message_signatures import HTTPMessageSigner, MappingKeyResolver
from sqlalchemy import text
from sqlalchemy.engine import make_url

from src.backend.domain.errors.runtime_session import RuntimeSessionConflictError
from src.backend.domain.machine_certificate import MachineLeaf
from src.backend.domain.owner_security import ReadyOwnerControl
from src.backend.infrastructure.adapters.runtime_signatures import ALGORITHM, TAG
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.models.runtime_enrollment import EnrollmentTargetInput
from src.backend.services.runtime_enrollment import RuntimeEnrollment
from tests.postgres_fixtures import PostgresTestCase

_ORIGIN = "https://runtime.fixture.invalid:8443"


@unittest.skipUnless(os.getenv("LIGHTHOUSE_TEST_OWNER_RUNTIME") == "1", "requires disposable runtime role")
class RuntimeEnrollmentPostgresTests(PostgresTestCase):
    def setUp(self):
        super().setUp()
        self.db = Database(make_url(self.url).set(username="lighthouse_runtime"))
        self.addCleanup(self.db.dispose)
        self.installation, self.owner, agent, runtime, machine, assoc = (uuid4() for _ in range(6))
        self.graph = dict(runtime_uid=runtime,machine_uid=machine,association_uid=assoc)
        with self.connection() as c:
            params = dict(installation=self.installation,owner=self.owner,agent=agent,r=runtime,m=machine,a=assoc)
            for sql in (
                "INSERT INTO owners(uid) VALUES(:owner)",
                "INSERT INTO installation_security(uid,owner_uid,authority_epoch,mode) VALUES(:installation,:owner,1,'ready')",
                "INSERT INTO agents(uid,name,description,status) VALUES(:agent,'Fixture','','active')",
                "INSERT INTO agent_runtimes(uid,agent_uid,name,description,status) VALUES(:r,:agent,'Fixture runtime','','pending_enrollment')",
                """INSERT INTO machines(uid,name,description,status,operating_system,registered_at)
                   VALUES(:m,'Fixture machine','','active','',clock_timestamp())""",
                "INSERT INTO runtime_machine_associations(uid,runtime_uid,machine_uid,started_at) VALUES(:a,:r,:m,clock_timestamp())",
            ):
                c.execute(text(sql),params)
        with self.db.open() as scope, scope.transactions.transaction(read_only=True):
            measured = scope.owner_security.current_database()
        self.context = ReadyOwnerControl(self.installation,self.owner,1,measured)
        self.control = Mock()
        self.control.read_ready.return_value = self.context
        self.fingerprint = "e"*64
        self.client = TestClient(create_runtime_app(self.db,self.control,_ORIGIN),base_url="https://127.0.0.1")
        self.addCleanup(self.client.close)

    def service(self, scope):
        return RuntimeEnrollment(scope.runtime_enrollment,scope.runtime_sessions,scope.registry,
            scope.owner_security,self.control,scope.owner_audit,scope.transactions)

    def fence(self):
        fence = Mock()
        fence.prepare_final.return_value = self.context
        fence.receipt.operation.uid = uuid4()
        return fence

    def message(self, route, model, fingerprint=None):
        return self.client.post(route,json=model,headers={
            "Content-Type":"application/json","Lighthouse-Machine-Certificate":fingerprint or self.fingerprint,
        })

    def register_machine(self):
        now = datetime.now(UTC)
        leaf = MachineLeaf(self.fingerprint,"a"*64,"b"*64,"1",now-timedelta(minutes=1),now+timedelta(hours=2))
        with self.db.open() as scope:
            registered = self.service(scope).register(self.graph["machine_uid"],leaf,self.fence())
        self.graph["machine_certificate_uid"] = registered.uid
        return registered

    def observe_activate(self):
        cert = self.register_machine()
        with self.db.open() as scope, self.assertRaises(RuntimeSessionConflictError):
            self.service(scope).activate(cert.uid,self.fence())
        probe = {"purpose":"certificate_probe","machine_certificate_uid":str(cert.uid)}
        self.assertEqual(self.message("/runtime/v1/challenges",probe,"f"*64).status_code,401)
        response = self.message("/runtime/v1/challenges",probe)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["state"],"registered")
        with self.db.open() as scope:
            active = self.service(scope).activate(cert.uid,self.fence())
        self.assertEqual(active.state.value,"active")

    def initial_credential(self):
        with self.db.open() as scope:
            result = self.service(scope).issue(EnrollmentTargetInput(**self.graph),self.fence())
        self.assertNotIn(result.credential,repr(result))
        return result

    def signed(self, challenge, purpose, private, fingerprint):
        route = "/runtime/v1/enrollments/complete" if purpose == "enrollment_complete" else "/runtime/v1/operations/recover"
        fields = {k:v for k,v in challenge.items() if k not in ("issued_at","expires_at","nonce")}
        wire = json.dumps(fields,separators=(",",":")).encode()
        message = SimpleNamespace(url=_ORIGIN+route,method="POST",headers={
            "Content-Type":"application/json","Lighthouse-Runtime":fields["runtime_uid"],
            "Lighthouse-Machine-Certificate":self.fingerprint,
        })
        signer = HTTPMessageSigner(signature_algorithm=ALGORITHM,
            key_resolver=MappingKeyResolver(private_keys={fingerprint:private},public_keys={}))
        signer.sign(message,key_id=fingerprint,body=wire,label="runtime",tag=TAG,
            nonce=challenge["nonce"],created=datetime.fromtimestamp(challenge["issued_at"],UTC),
            expires=datetime.fromtimestamp(challenge["expires_at"],UTC),
            covered_component_ids=("@method","@authority","@target-uri","content-type","content-digest",
                                   "lighthouse-runtime","lighthouse-machine-certificate"))
        return self.client.post(route,headers=message.headers,content=wire)

    def test_certificate_observation_and_competing_one_use_upload_then_proof_and_recovery(self):
        self.observe_activate()
        auth = self.initial_credential()
        private = ec.generate_private_key(ec.SECP256R1())
        spki = private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        fp = sha256(spki).hexdigest()
        graph = {k:str(v) for k,v in self.graph.items()} | {
            "authority_epoch":1,"audience":f"urn:lighthouse:installation:{self.installation}:runtime:v1",
        }
        common = graph | {
            "authorization_uid":str(auth.uid),"credential":auth.credential,
            "public_spki":base64.b64encode(spki).decode(),
        }
        self.assertEqual(self.message("/runtime/v1/enrollments",common | {"operation_uid":str(uuid4())},"f"*64).status_code,401)
        operations = [str(uuid4()),str(uuid4())]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda op:self.message("/runtime/v1/enrollments",common | {"operation_uid":op}),operations))
        self.assertCountEqual([r.status_code for r in results],[200,401],[r.text for r in results])
        result = next(r.json() for r in results if r.status_code==200)
        self.assertEqual(result["state"],"candidate")
        with self.connection() as c:
            self.assertEqual(c.scalar(text("SELECT status FROM agent_runtimes")),"pending_enrollment")
            self.assertEqual(c.scalar(text("SELECT count(*) FROM runtime_authentication_keys")),1)
            self.assertEqual(c.scalar(text("SELECT count(*) FROM runtime_sessions")),0)
        query = graph | {"operation_uid":result["operation_uid"],"fingerprint":fp}

        def challenge(purpose):
            response = self.message("/runtime/v1/challenges",query | {"purpose":purpose})
            self.assertEqual(response.status_code,200,response.text)
            return response.json()

        pending = self.signed(challenge("operation_recovery"),"operation_recovery",private,fp)
        self.assertEqual(pending.status_code,202,pending.text)
        self.assertEqual(pending.json(),result)
        request = challenge("enrollment_complete")
        activated = self.signed(request,"enrollment_complete",private,fp)
        self.assertEqual(activated.status_code,200,activated.text)
        self.assertEqual(activated.json()["state"],"active")
        self.assertEqual(self.signed(request,"enrollment_complete",private,fp).status_code,401)
        recovered = self.signed(challenge("operation_recovery"),"operation_recovery",private,fp)
        self.assertEqual(recovered.status_code,200,recovered.text)
        self.assertEqual(activated.json(),recovered.json())
        with self.connection() as c:
            self.assertEqual(c.scalar(text("SELECT status FROM agent_runtimes")),"active")
            self.assertEqual(c.scalar(text("SELECT count(*) FROM runtime_sessions")),0)
            self.assertEqual(c.scalar(text("SELECT count(*) FROM audit_events WHERE kind='enrollment_activate'")),1)


    def test_candidate_history_after_cutoff_returns_no_descriptor(self):
        """Keep candidate proofs bound while releasing no post-retention result bytes."""
        self.observe_activate()
        auth = self.initial_credential()
        private = ec.generate_private_key(ec.SECP256R1())
        spki = private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        fp = sha256(spki).hexdigest()
        graph = {k: str(v) for k, v in self.graph.items()} | {
            "authority_epoch": 1, "audience": f"urn:lighthouse:installation:{self.installation}:runtime:v1",
            "operation_uid": str(uuid4()),
        }
        submit = self.message("/runtime/v1/enrollments", graph | {
            "authorization_uid": str(auth.uid), "credential": auth.credential,
            "public_spki": base64.b64encode(spki).decode(),
        })
        self.assertEqual(submit.status_code, 200)
        # Age only the synthetic fixture's pending receipt, leaving PKI and the
        # one-use token/proof deadlines valid on their independent timelines.
        with self.connection() as db:
            db.execute(text("""UPDATE runtime_authentication_operations
                SET created_at=clock_timestamp()-interval '3 minutes',
                    recovery_expires_at=clock_timestamp()-interval '1 minute'
                WHERE uid=:uid"""), {"uid": graph["operation_uid"]})
        body = graph | {"fingerprint": fp, "purpose": "operation_recovery"}
        fresh = self.message("/runtime/v1/challenges", body)
        self.assertEqual(fresh.status_code, 200)
        self.assertEqual(self.signed(fresh.json(), "operation_recovery",
                                    ec.generate_private_key(ec.SECP256R1()), fp).status_code, 401)
        outcome = self.signed(fresh.json(), "operation_recovery", private, fp)
        self.assertEqual((outcome.status_code, outcome.json()),
                         (410, {"code": "runtime_result_retention_elapsed"}))
        self.assertEqual(self.signed(fresh.json(), "operation_recovery", private, fp).status_code, 401)
        with self.connection() as db:
            self.assertEqual(db.scalar(text("SELECT state FROM runtime_authentication_keys")), "candidate")
            self.assertEqual(db.scalar(text("SELECT count(*) FROM runtime_sessions")), 0)

    def test_revoking_exact_pending_credential_blocks_candidate_activation(self):
        self.observe_activate()
        auth = self.initial_credential()
        private = ec.generate_private_key(ec.SECP256R1())
        spki = private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        fp = sha256(spki).hexdigest()
        graph = {k:str(v) for k,v in self.graph.items()} | {
            "authority_epoch":1,"audience":f"urn:lighthouse:installation:{self.installation}:runtime:v1",
            "operation_uid":str(uuid4()),
        }
        submit = self.message("/runtime/v1/enrollments",graph | {
            "authorization_uid":str(auth.uid),"credential":auth.credential,"public_spki":base64.b64encode(spki).decode(),
        })
        self.assertEqual(submit.status_code,200,submit.text)
        created = self.message("/runtime/v1/challenges",graph | {"fingerprint":fp,"purpose":"enrollment_complete"})
        self.assertEqual(created.status_code,200,created.text)
        with self.db.open() as scope:
            self.service(scope).revoke(auth.uid,self.fence())
        self.assertEqual(self.signed(created.json(),"enrollment_complete",private,fp).status_code,401)
        with self.connection() as c:
            self.assertEqual(c.scalar(text("SELECT state FROM runtime_authentication_keys")),"revoked")
            self.assertEqual(c.scalar(text("SELECT outcome FROM runtime_authentication_operations")),"revoked")
            self.assertTrue(c.scalar(text("SELECT invalidated_at IS NOT NULL FROM runtime_authentication_challenges")))
            self.assertEqual(c.scalar(text("SELECT status FROM agent_runtimes")),"pending_enrollment")
