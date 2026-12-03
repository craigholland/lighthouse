"""Warm distinct synthetic Runtime identities for the disposable transport capacity cell."""

from base64 import b64decode
from datetime import timedelta
from hashlib import sha256
import os
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import text

from src.backend.infrastructure.adapters.machine_leaf import MachineLeafVerifier
from src.backend.infrastructure.database.sqlalchemy.session import Database


def register_machines(db, control, data, enrollment, fence):
    """Register distinct synthetic Machines with verified fixture-leaf identities."""
    first, size = data["first"], data["size"]
    count = int(os.environ["FIXTURE_SPLIT_CERTIFICATES"])
    if type(first) is not int or type(size) is not int or not (0 <= first < count <= 100
            and 1 <= size <= 16 and first + size <= count):
        raise ValueError("Unsupported disposable Machine batch")
    public = Path("/public-fixture-leaves")
    verifier = MachineLeafVerifier(Path("/trust/machine-ca.pem").read_bytes())
    admin = Database(db.engine.url.set(username="postgres"))
    machines = [uuid4() for _ in range(size)]
    try:
        with admin.engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO machines(uid,name,description,status,operating_system,registered_at) "
                "VALUES (:uid,'Synthetic capacity machine','','active','linux',clock_timestamp())"
            ), [{"uid": uid} for uid in machines])
        results = []
        for offset, uid in enumerate(machines):
            with db.open() as scope:
                with scope.transactions.transaction(read_only=True):
                    now = scope.runtime_sessions.now()
                leaf = verifier.verify((public/f"capacity-{first + offset:03d}.pem").read_bytes(), now=now)
                certificate = enrollment(scope, control).register(uid, leaf, fence(control.read_ready()))
                results.append({"machine":str(uid), "certificate":str(certificate.uid)})
        return {"machines":results}
    finally:
        admin.dispose()


def warm(db, control, data):
    """Create only synthetic exact keys and already-connected one-slot Sessions."""
    rows = data["rows"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError("Invalid fixture warm batch")
    context = control.read_ready()
    admin = Database(db.engine.url.set(username="postgres"))
    try:
        with admin.engine.begin() as conn:
            now = conn.scalar(text("SELECT clock_timestamp()"))
            owner_session = uuid4()
            conn.execute(text("UPDATE owner_sessions SET revoked_at=:now WHERE revoked_at IS NULL"),{"now":now})
            conn.execute(text("INSERT INTO owner_sessions(uid,owner_uid,authority_epoch,verifier,created_at,last_activity_at) "
                              "VALUES (:uid,:owner,1,:hash,:now,:now)"),
                         dict(uid=owner_session,owner=context.owner_uid,hash=uuid4().bytes+uuid4().bytes,now=now))
            seeds, fingerprints = [], {}
            for item in rows:
                machine, certificate = UUID(item["machine"]), UUID(item["certificate"])
                if (machine, certificate) not in fingerprints:
                    fingerprints[machine, certificate] = conn.execute(text(
                        "UPDATE machine_certificates SET state='active',observed_at=coalesce(observed_at,:now),"
                        "activated_at=coalesce(activated_at,:now) WHERE uid=:cert AND machine_uid=:machine RETURNING fingerprint"
                    ),dict(now=now,cert=certificate,machine=machine)).scalar_one()
                cert = fingerprints[machine, certificate]
                ids = {key:uuid4() for key in ("agent","runtime","association","key","grant","integration","op","session","presence")}
                spki = b64decode(item["spki"],validate=True)
                q = ids | {"machine":machine,"cert":certificate,"now":now,"lease":now+timedelta(seconds=60),
                           "expiry":now+timedelta(minutes=2),"retain":now+timedelta(hours=24),"hash":bytes.fromhex(item["verifier"]),
                           "scope":owner_session,"grant_digest":uuid4().bytes+uuid4().bytes,"spki":spki,"key_digest":sha256(spki).hexdigest(),
                           "ctx":str(ids["runtime"]),"env":uuid4()}
                statements = (
                    "INSERT INTO agents(uid,name,description,status) VALUES (:agent,'Synthetic','','active')",
                    "INSERT INTO agent_runtimes(uid,agent_uid,name,description,status,fence_counter) VALUES (:runtime,:agent,'Synthetic','','active',1)",
                    "INSERT INTO runtime_machine_associations(uid,runtime_uid,machine_uid,started_at) VALUES (:association,:runtime,:machine,:now)",
                    "INSERT INTO runtime_authentication_keys(uid,runtime_uid,public_spki,fingerprint,algorithm,authority_epoch,state,created_at,proven_at,activated_at) "
                    "VALUES (:key,:runtime,:spki,:key_digest,'ecdsa-p256-sha256',1,'active',:now,:now,:now)",
                    "INSERT INTO owner_grants(uid,operation_uid,session_uid,epoch,method,path,body_digest,challenge,issued_at,expires_at,attempted_at,verified_at,claimed_at,outcome) "
                    "VALUES (:grant,:grant,:scope,1,'POST','/synthetic',:grant_digest,:grant_digest,:now,:expiry,:now,:now,:now,'succeeded')",
                    "INSERT INTO runtime_integrations(uid,runtime_uid,agent_uid,adapter_id,adapter_version,protocol_profile_digest,configuration_fingerprint,"
                    "environment_uid,context_id,owner_operation_uid,bound_at) "
                    "VALUES (:integration,:runtime,:agent,'synthetic','capacity',repeat('a',64),repeat('b',64),:env,:ctx,:grant,:now)",
                    "INSERT INTO runtime_authentication_operations(uid,runtime_uid,authentication_key_uid,machine_uid,machine_certificate_uid,"
                    "association_uid,authority_epoch,purpose,integration_uid,execution_verifier,created_at,proposal_expires_at,recovery_expires_at,"
                    "expected_counter,proposed_session_uid,proposed_counter) "
                    "VALUES (:op,:runtime,:key,:machine,:cert,:association,1,'session_create',:integration,:hash,:now,:expiry,:retain,0,:session,1)",
                    "INSERT INTO runtime_sessions(uid,runtime_uid,authentication_key_uid,machine_uid,machine_certificate_uid,association_uid,"
                    "operation_uid,authority_epoch,fence_counter,created_at,lease_expires_at) "
                    "VALUES (:session,:runtime,:key,:machine,:cert,:association,:op,1,1,:now,:lease)",
                    "UPDATE runtime_authentication_operations SET result_session_uid=:session,outcome='committed',resolved_at=:now WHERE uid=:op",
                    "INSERT INTO runtime_session_presence(uid,session_uid,runtime_uid,integration_uid,authority_epoch,fence_counter,"
                    "current_lease_expires_at,execution_verifier,sequence,closed_intent_number) "
                    "VALUES (:presence,:session,:runtime,:integration,1,1,:lease,:hash,0,0)",
                )
                for statement in statements:
                    conn.execute(text(statement),q)
                seeds.append({"runtime_uid":str(ids["runtime"]),"authentication_key_uid":str(ids["key"]),
                              "machine_uid":str(machine),"machine_certificate_uid":str(certificate),
                              "association_uid":str(ids["association"]),"integration_uid":str(ids["integration"]),
                              "session_uid":str(ids["session"]),"operation_uid":str(ids["op"]),
                              "installation_uid":str(context.installation_uid),"authority_epoch":1,
                              "audience":f"urn:lighthouse:installation:{context.installation_uid}:runtime:v1",
                              "session_fence":{"authority_epoch":1,"counter":1},"fingerprint":cert})
            return {"identities":seeds}
    finally:
        admin.dispose()


def locks(db):
    """Sample concurrent lock waiters without reading query text or session data."""
    with db.engine.connect() as conn:
        return {"lock_waiters": conn.scalar(text(
            "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() "
            "AND usename=current_user AND wait_event_type='Lock'"
        ))}


def counts(db):
    """Observe only aggregate capacity evidence; never return proof or execution data."""
    with db.engine.connect() as conn:
        return dict(conn.execute(text("""
                SELECT (SELECT count(*) FROM runtime_session_presence p JOIN runtime_integrations i ON i.uid=p.integration_uid
                        WHERE i.adapter_version='capacity' AND p.current_lease_expires_at>clock_timestamp()) AS healthy,
                       (SELECT count(*) FROM runtime_presence_challenges) AS pending,
                       (SELECT coalesce(max(cardinality(accepted)),0) FROM runtime_presence_admission) AS issuance_high_water,
                       (SELECT count(*) FROM runtime_observations) AS observations
            """)).mappings().one())
