"""Control only named synthetic PostgreSQL fixtures and withhold two committed replies."""

import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.engine import make_url

from src.backend.infrastructure.adapters.machine_leaf import MachineLeafVerifier
from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api import runtime_startup
from src.backend.services.models.runtime_enrollment import EnrollmentTargetInput
from src.backend.services.models.runtime_sessions import SessionProposalView
from src.backend.services.runtime_enrollment import RuntimeEnrollment
from src.backend.services.runtime_sessions import RuntimeSessions
from src.backend.services.runtime_integration import RuntimeIntegrations
from src.backend.services.models.runtime_integration import BindRuntimeIntegration

TAG = os.environ["FIXTURE_TAG"]
ROOT = Path("/state")


def database():
    """Refuse to treat arbitrary configuration or an existing stack as a fixture."""
    settings = RuntimeSettings.from_environment()
    url = make_url(settings.database_url)
    if (not re.fullmatch(r"lhwire-[a-f0-9]{12}", TAG)
            or url.host != "fixture-pg" or url.database != "lighthousedb"
            or url.username != "lighthouse_runtime" or not url.password.startswith(TAG)):
        raise ValueError("Not a disposable Runtime wire database")
    return Database(url)


def fixture_input():
    """Read a bounded synthetic command without echoing its body."""
    raw = sys.stdin.buffer.read(32769)
    if len(raw) > 32768:
        raise ValueError("Fixture command too large")
    return json.loads(raw)


class SyntheticFence:
    """Exercise real protected service transactions without an OS Owner ceremony."""

    def __init__(self, context, session_uid=None, grant_uid=None):
        self.context = context
        self.receipt = SimpleNamespace(
            operation=SimpleNamespace(uid=uuid4()),
            principal=SimpleNamespace(session_uid=session_uid), grant_uid=grant_uid,
        )

    def prepare_final(self):
        return self.context

    def require_final(self, context):
        assert self.context == context

    def record_success(self, _uid):
        pass

    def record_failure(self, _cause):
        pass


def enrollment(scope, control):
    """Wire the same per-transaction capabilities as the native Owner surface."""
    return RuntimeEnrollment(scope.runtime_enrollment, scope.runtime_sessions, scope.registry,
                             scope.owner_security, control, scope.owner_audit, scope.transactions)


def seed(db):
    """Create two identifiable pending fixture Runtimes with real certificate registration."""
    admin = Database(db.engine.url.set(username="postgres"))
    try:
        owner, installation = uuid4(), uuid4()
        with admin.engine.begin() as conn:
            conn.execute(text("INSERT INTO owners(uid) VALUES (:owner)"), {"owner": owner})
            conn.execute(text("INSERT INTO installation_security(uid,owner_uid,authority_epoch,mode) "
                              "VALUES (:installation,:owner,1,'ready')"), {"installation": installation, "owner": owner})
        with db.open() as scope, scope.transactions.transaction(read_only=True):
            identity = scope.owner_security.current_database()
        control_path = ROOT / "control.json"
        control_path.write_text(json.dumps({
            "version": 1, "installation_uid": str(installation), "owner_uid": str(owner),
            "authority_epoch": 1, "initialized": True, "recovery_code_uid": str(uuid4()),
            "recovery_code_verifier": "a" * 64, "pending_operation_uid": None, "pending_authority_epoch": None,
            "database": {"system_identifier": identity.system_identifier, "database_oid": identity.database_oid},
            "mode": "ready",
        }), encoding="utf-8")
        control = ProtectedOwnerControlFile(control_path)
        verifier = MachineLeafVerifier(Path("/trust/machine-ca.pem").read_bytes())
        results = {}
        for platform, path in (("windows", "machine"), ("linux", "linux")):
            ids = dict(agent=uuid4(), runtime_uid=uuid4(), machine_uid=uuid4(), association_uid=uuid4())
            with admin.engine.begin() as conn:
                for statement in (
                    "INSERT INTO agents(uid,name,description,status) VALUES (:agent,:name,'','active')",
                    "INSERT INTO agent_runtimes(uid,agent_uid,name,description,status) "
                    "VALUES (:runtime_uid,:agent,:name,'','pending_enrollment')",
                    "INSERT INTO machines(uid,name,description,status,operating_system,registered_at) "
                    "VALUES (:machine_uid,:name,'','active',:name,clock_timestamp())",
                    "INSERT INTO runtime_machine_associations(uid,runtime_uid,machine_uid,started_at) "
                    "VALUES (:association_uid,:runtime_uid,:machine_uid,clock_timestamp())",
                ):
                    conn.execute(text(statement), dict(ids, name=platform))
            with db.open() as scope:
                with scope.transactions.transaction(read_only=True):
                    now = scope.runtime_sessions.now()
                public_leaf = Path(f"/trust/{path}.pem").read_bytes()
                cert = enrollment(scope, control).register(
                    ids["machine_uid"], verifier.verify(public_leaf, now=now), SyntheticFence(control.read_ready()),
                )
            results[platform] = {**{k: str(ids[k]) for k in ("runtime_uid", "machine_uid", "association_uid")},
                                 "machine_certificate_uid": str(cert.uid), "fingerprint": cert.fingerprint,
                                 "authority_epoch": 1, "audience": f"urn:lighthouse:installation:{installation}:runtime:v1"}
        return results
    finally:
        admin.dispose()


def grant(db, operation, proposal, control):
    """Seed exactly one disposable Owner Session/grant and exercise real proposal approval."""
    admin = Database(db.engine.url.set(username="postgres"))
    try:
        uid, grant_uid, command = uuid4(), uuid4(), uuid4()
        params = dict(uid=uid, grant=grant_uid, command=command, owner=control.read_ready().owner_uid,
                      verifier=uid.bytes + command.bytes)
        with admin.engine.begin() as conn:
            conn.execute(text("UPDATE owner_sessions SET revoked_at=clock_timestamp() WHERE revoked_at IS NULL"))
            conn.execute(text("INSERT INTO owner_sessions(uid,owner_uid,authority_epoch,verifier,created_at,last_activity_at) "
                              "VALUES (:uid,:owner,1,:verifier,statement_timestamp(),statement_timestamp())"), params)
            conn.execute(text("""INSERT INTO owner_grants(uid,operation_uid,session_uid,epoch,method,path,
                body_digest,challenge,issued_at,expires_at,attempted_at,verified_at,claimed_at,outcome)
                VALUES (:grant,:command,:uid,1,'POST','/synthetic',:verifier,:verifier,statement_timestamp(),
                statement_timestamp()+interval '2 minutes',statement_timestamp(),statement_timestamp(),
                statement_timestamp(),'succeeded')"""), params)
        with db.open() as scope:
            service = RuntimeSessions(scope.runtime_sessions, scope.registry, scope.owner_security, control,
                                      scope.owner_sessions, scope.owner_audit, scope.transactions)
            service.approve(UUID(operation), SessionProposalView.model_validate(proposal),
                            SyntheticFence(control.read_ready(), uid, grant_uid))
        return {"approved": True}
    finally:
        admin.dispose()



def bind_integration(db, runtime_uid, control):
    """Give only the selected disposable Runtime one synthetic protected binding."""
    admin = Database(db.engine.url.set(username="postgres"))
    try:
        session, grant_uid, operation = uuid4(), uuid4(), uuid4()
        params = dict(session=session, grant=grant_uid, operation=operation, owner=control.read_ready().owner_uid,
                      verifier=session.bytes + operation.bytes)
        with admin.engine.begin() as conn:
            conn.execute(text("UPDATE owner_sessions SET revoked_at=clock_timestamp() WHERE revoked_at IS NULL"))
            conn.execute(text("INSERT INTO owner_sessions(uid,owner_uid,authority_epoch,verifier,created_at,last_activity_at) "
                              "VALUES (:session,:owner,1,:verifier,statement_timestamp(),statement_timestamp())"), params)
            conn.execute(text("""INSERT INTO owner_grants(uid,operation_uid,session_uid,epoch,method,path,
                body_digest,challenge,issued_at,expires_at,attempted_at,verified_at,claimed_at,outcome)
                VALUES (:grant,:operation,:session,1,'POST','/synthetic',:verifier,:verifier,statement_timestamp(),
                statement_timestamp()+interval '2 minutes',statement_timestamp(),statement_timestamp(),
                statement_timestamp(),'succeeded')"""), params)
        command = BindRuntimeIntegration.model_validate({
            "expected_integration_uid": None, "selection": {"adapter_id":"synthetic", "adapter_version":"test",
            "protocol_profile_digest":"a"*64, "configuration_fingerprint":"a"*64, "environment_uid":str(uuid4()),
            "context_id":"fixture-only"},
        })
        with db.open() as scope:
            fence = SyntheticFence(control.read_ready(), session, grant_uid)
            fence.receipt.operation.uid = operation
            service = RuntimeIntegrations(scope.runtime_integrations, scope.registry,
                                          scope.runtime_sessions, scope.transactions)
            return {"uid":str(service.bind(UUID(runtime_uid), command, fence).uid)}
    finally:
        admin.dispose()

def execute(db, action):
    """Run one guarded test-only Owner action or observe the original durable result."""
    control = ProtectedOwnerControlFile(ROOT / "control.json")
    data = fixture_input()
    if action in ("capacity-warm", "capacity-counts", "capacity-locks", "capacity-machines"):
        from capacity_seed import warm, counts, locks, register_machines
        if action == "capacity-locks":
            return locks(db)
        if action == "capacity-counts":
            return counts(db)
        if action == "capacity-machines":
            return register_machines(db, control, data, enrollment, SyntheticFence)
        return warm(db, control, data)
    if action == "authorize":
        target = EnrollmentTargetInput.model_validate(data)
        with db.open() as scope:
            signer = SyntheticFence(control.read_ready())
            workflow = enrollment(scope, control)
            workflow.activate(target.machine_certificate_uid, signer)
            return workflow.issue(target, signer).model_dump(mode="json")
    if action == "bind":
        return bind_integration(db, data["runtime_uid"], control)
    if action == "approve":
        return grant(db, data["operation"], data["proposal"], control)
    if action == "observe":
        with db.open() as scope, scope.transactions.transaction(read_only=True):
            operation = scope.runtime_sessions.operation(UUID(data["operation"]), lock=False)
            assert operation.outcome == "committed"
            session = scope.runtime_sessions.result_session(operation.result_session_uid, lock=False)
            return {"uid": str(session.uid), "counter": session.fence.counter,
                    "lease_expires_at": session.lease_expires_at.isoformat(), "outcome": operation.outcome}
    if action in ("closure-state", "closure-fault", "closure-revoke"):
        if os.environ.get("FIXTURE_G1_FAULTS") != "1":
            raise ValueError("G1 closure fixture not selected")
        if action == "closure-fault":
            if set(data) != {"stage", "runtime_uid"} or data["stage"] not in (
                    "before-heartbeat", "after-heartbeat", "after-recovery-issuance"):
                raise ValueError("Unsupported fixture fault")
            UUID(data["runtime_uid"])
            path = ROOT / "closure-fault.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return {"armed":True}
        if action == "closure-revoke":
            with db.open() as scope:
                enrollment(scope, control).revoke_public_authority(
                    UUID(data["certificate_uid"]), machine_certificate=True,
                    fence=SyntheticFence(control.read_ready()),
                )
            return {"revoked":True}
        with db.open() as scope, scope.transactions.transaction(read_only=True):
            connection = scope.runtime_sessions._db
            row = connection.execute(text("SELECT sequence,closed_intent_number,current_lease_expires_at "
                "FROM runtime_session_presence WHERE runtime_uid=:uid"), {"uid":UUID(data["runtime_uid"])}).one()
            proofs = connection.execute(text("SELECT c.uid FROM runtime_presence_challenges c "
                "JOIN runtime_session_presence p ON p.uid=c.presence_uid "
                "WHERE p.runtime_uid=:uid ORDER BY c.uid"), {"uid":UUID(data["runtime_uid"])}).scalars().all()
            return {"sequence":row.sequence, "closed":row.closed_intent_number,
                    "lease":row.current_lease_expires_at.isoformat(), "proof_uids":[str(uid) for uid in proofs]}
    raise ValueError("Unexpected fixture action")


def closure_fault_wrapper(original):
    """Drop one explicitly armed synthetic request before or after its transaction."""
    def build(*args, **kwargs):
        app = original(*args, **kwargs)

        async def withhold(scope, receive, send):
            fault_path = ROOT / "closure-fault.json"
            fault = json.loads(fault_path.read_text()) if fault_path.exists() else None
            path = scope.get("path")
            raw = b""
            if fault is not None and path in ("/runtime/v1/heartbeats", "/runtime/v1/challenges"):
                while True:
                    message = await receive()
                    raw += message.get("body", b"")
                    if len(raw) > 32768:
                        raise ValueError("Oversized synthetic fixture request")
                    if not message.get("more_body", False):
                        break
                body = json.loads(raw)
                matches = body.get("runtime_uid") == fault["runtime_uid"] and (
                    path == "/runtime/v1/heartbeats" and fault["stage"] in ("before-heartbeat", "after-heartbeat")
                    or path == "/runtime/v1/challenges" and body.get("purpose") == "heartbeat_recovery"
                    and fault["stage"] == "after-recovery-issuance")
                if matches:
                    fault_path.unlink()
                    if fault["stage"] == "before-heartbeat":
                        await send({"type":"http.response.start", "status":200,
                                    "headers":[(b"content-length", b"1")]})
                        raise ConnectionAbortedError("synthetic pre-commit loss")
                else:
                    fault = None

                async def replay_body():
                    return {"type":"http.request", "body":raw}

                receive = replay_body
            else:
                fault = None

            async def forward(message):
                if fault is not None and message["type"] == "http.response.body":
                    raise ConnectionAbortedError("synthetic committed response loss")
                await send(message)

            await app(scope, receive, forward)
        return withhold
    return build


def fault_wrapper(original):
    """Discard a committed create/replace response after sending its HTTP header."""

    def build(*args, **kwargs):
        application = original(*args, **kwargs)

        async def withhold(scope, receive, send):
            drop = False

            async def forward(message):
                nonlocal drop
                if message["type"] == "http.response.start":
                    path = scope.get("path")
                    drop = path in ("/runtime/v1/sessions", "/runtime/v1/heartbeats") and message["status"] == 200
                elif drop:
                    kind = "heartbeat" if scope.get("path") == "/runtime/v1/heartbeats" else "Session"
                    print(f"Fixture withheld committed {kind} result", flush=True)
                    raise ConnectionAbortedError("synthetic response loss")
                await send(message)

            await application(scope, receive, forward)

        return withhold

    return build


def main():
    """Validate fixture bindings, then run only the selected disposable action."""
    selected, = sys.argv[1:]
    db = database()
    try:
        if selected in ("serve","serve-capacity"):
            import runpy
            if selected == "serve" or os.environ.get("FIXTURE_G1_FAULTS") == "journaled":
                runtime_startup.create_runtime_app = fault_wrapper(runtime_startup.create_runtime_app)
            elif os.environ.get("FIXTURE_G1_FAULTS") == "1":
                runtime_startup.create_runtime_app = closure_fault_wrapper(runtime_startup.create_runtime_app)
            elif os.environ.get("FIXTURE_CAPACITY_DIAGNOSTIC") == "1":
                from capacity_diagnostics import install
                install()
            sys.argv[:] = ["lighthouse", "--runtime-pair"]
            runpy.run_module("src.backend.services.api", run_name="__main__")
            return
        result = seed(db) if selected == "seed" else execute(db, selected)
        print(json.dumps(result), flush=True)
    finally:
        db.dispose()


if __name__ == "__main__":
    main()
