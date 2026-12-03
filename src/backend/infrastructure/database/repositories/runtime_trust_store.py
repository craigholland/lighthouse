"""Map public Runtime trust evidence and its denial state to PostgreSQL."""

from dataclasses import asdict
from datetime import datetime
import json
from uuid import UUID, uuid4

from sqlalchemy import cast, case, func, select, text, Text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.machine_certificate import issuer_serial_digest
from src.backend.domain.runtime_recovery_plan import plan_pass4_recovery
from src.backend.domain.runtime_trust_inventory import (
    INVENTORY_MAX_ENTRIES, ManifestCapture, ParticipationCapture, Pass4TrustCapture,
    RuntimeRecoveryReceipt, RuntimeTrustInventory, TrustEntry, TrustKind, VerificationCapture,
)
from src.backend.infrastructure.database.models.capability_records import (
    CAPABILITY_MANIFESTS, CAPABILITY_REVISIONS, CAPABILITY_VERIFICATIONS,
)
from src.backend.infrastructure.database.models.registry_records import (
    AgentRecord as Agent, AssociationRecord as Association, MachineRecord as Machine, RuntimeRecord as Runtime,
)
from src.backend.infrastructure.database.models.runtime_authority_records import (
    EnrollmentAuthorizationRecord as Authorization, MachineCertificateRecord as Certificate,
    RuntimeAuthenticationChallengeRecord as Challenge, RuntimeAuthenticationKeyRecord as Key,
    RuntimeAuthenticationOperationRecord as Operation, RuntimeCredentialRetirementRecord as Tombstone,
    RuntimeKeyTransitionRecord as Transition, RuntimeRecoveryRecord as Recovery, RuntimeSessionRecord as Lease,
)
from src.backend.infrastructure.database.repositories._operations import operation


class SqlRuntimeTrustStore:
    """Run bounded evidence capture and retirement in the caller's exact transaction."""

    def __init__(self, session: Session) -> None:
        """Share the worker-local Owner/Registry transaction rather than opening a new one."""
        self._db = session

    def entries(self) -> tuple[TrustEntry, ...]:
        """Capture public fields in stable order, failing on any partial-boundary result."""
        entries = []
        shapes = (
            (TrustKind.AGENT, select(Agent.uid,Agent.status).order_by(Agent.uid)),
            (TrustKind.RUNTIME, select(Runtime.uid,Runtime.status).order_by(Runtime.uid)),
            (TrustKind.MACHINE, select(Machine.uid,Machine.status).order_by(Machine.uid)),
            (TrustKind.ASSOCIATION, select(Association.uid,
                case((Association.ended_at.is_(None),"open"),else_="closed"),
                Association.runtime_uid,Association.machine_uid).order_by(Association.uid)),
            (TrustKind.RUNTIME_KEY, select(Key.uid,Key.state,Key.fingerprint,Key.authority_epoch,Key.runtime_uid)
                .order_by(Key.uid)),
            (TrustKind.MACHINE_CERTIFICATE,
                select(Certificate.uid,Certificate.state,Certificate.fingerprint,Certificate.authority_epoch,
                       Certificate.machine_uid,Certificate.public_key_fingerprint,Certificate.issuer_fingerprint,
                       Certificate.serial).order_by(Certificate.uid)),
            (None, select(Tombstone.uid,Tombstone.kind,Tombstone.fingerprint,Tombstone.source_epoch)
                .order_by(Tombstone.uid)),
        )
        with operation(self._db):
            for kind, query in shapes:
                remaining = INVENTORY_MAX_ENTRIES-len(entries)
                rows = self._db.execute(query.limit(remaining+1)).all()
                if len(rows)>remaining:
                    raise OwnerRecoveryRequiredError()
                entries.extend(self._entry(kind,row) for row in rows)
        return tuple(entries)


    def pass4_capture(self, *, remaining: int, include_gaps: bool = True) -> Pass4TrustCapture:
        """Capture public high-water summaries with one shared non-truncating bound."""
        m, r, v = CAPABILITY_MANIFESTS.c, CAPABILITY_REVISIONS.c, CAPABILITY_VERIFICATIONS.c
        child = CAPABILITY_VERIFICATIONS.alias("successor")
        shapes = (
            (ParticipationCapture, select(Runtime.uid, Runtime.participation_mode, Runtime.participation_version,
                Runtime.participation_owner_operation_uid, Runtime.participation_changed_at, Runtime.participation_recovery_uid).order_by(Runtime.uid)),
            (ManifestCapture, select(m.uid, m.agent_uid, m.runtime_uid, r.uid, func.encode(r.digest, "hex"), m.high_water
                ).select_from(CAPABILITY_MANIFESTS).join(CAPABILITY_REVISIONS, r.uid == m.revision_uid).order_by(m.uid)),
            (VerificationCapture, select(v.uid, v.revision_uid, func.encode(v.criterion_digest, "hex"),
                func.encode(v.scope_digest, "hex"), func.encode(func.sha256(func.convert_to(
                    cast(func.to_jsonb(CAPABILITY_VERIFICATIONS.table_valued()), Text), "UTF8")), "hex")
                ).where(~select(child.c.uid).where(child.c.previous_uid == v.uid).exists()).order_by(v.uid)),
        )
        results = []
        with operation(self._db):
            for convert, query in shapes:
                rows = self._db.execute(query.limit(remaining + 1)).all()
                if len(rows) > remaining:
                    raise OwnerRecoveryRequiredError()
                results.append(tuple(convert(*row) for row in rows))
                remaining -= len(rows)
            if include_gaps:
                prior = self._db.scalar(select(Recovery.pass4_gaps).order_by(Recovery.authority_epoch.desc()).limit(1)) or {}
                modes, stored_heads, stored_verifications = results
                heads = {(row.agent_uid,row.runtime_uid):row for row in stored_heads}
                verifications = {row.uid:row for row in stored_verifications}
                for raw in prior.get("manifest_heads", ()):
                    row = ManifestCapture(UUID(raw["uid"]),UUID(raw["agent_uid"]),
                        UUID(raw["runtime_uid"]) if raw["runtime_uid"] else None,UUID(raw["revision_uid"]),
                        raw["revision_digest"],raw["high_water"])
                    scope = (row.agent_uid,row.runtime_uid)
                    if scope not in heads or heads[scope].high_water < row.high_water:
                        heads[scope] = row
                for raw in prior.get("verification_heads", ()):
                    row = VerificationCapture(UUID(raw["uid"]),UUID(raw["revision_uid"]),raw["criterion_digest"],
                                               raw["scope_digest"],raw["result_digest"])
                    verifications.setdefault(row.uid,row)
                additions = len(heads)+len(verifications)-len(stored_heads)-len(stored_verifications)
                if additions > remaining:
                    raise OwnerRecoveryRequiredError()
                results = (modes,tuple(sorted(heads.values(),key=lambda row:row.uid)),
                           tuple(sorted(verifications.values(),key=lambda row:row.uid)))
        return Pass4TrustCapture(*results)

    @staticmethod
    def _entry(kind: TrustKind | None, row) -> TrustEntry:
        """Map each query's finite projection without selecting a secret-bearing column."""
        if kind is TrustKind.ASSOCIATION:
            return TrustEntry(kind,row[0],row[1],runtime_uid=row[2],machine_uid=row[3])
        if kind is TrustKind.RUNTIME_KEY:
            return TrustEntry(kind,row[0],row[1],row[2],row[3],runtime_uid=row[4])
        if kind is TrustKind.MACHINE_CERTIFICATE:
            return TrustEntry(kind,row[0],row[1],row[2],row[3],machine_uid=row[4],
                leaf_key_fingerprint=row[5],issuer_serial_digest=issuer_serial_digest(row[6],row[7]))
        if kind is None:
            kind = {"runtime_key":TrustKind.RETIRED_KEY,"machine_certificate":TrustKind.RETIRED_CERTIFICATE,
                    "machine_public_key":TrustKind.RETIRED_MACHINE_KEY,
                    "machine_issuer_serial":TrustKind.RETIRED_ISSUER_SERIAL}[row[1]]
            return TrustEntry(kind,row[0],"revoked",row[2],row[3])
        return TrustEntry(kind,row[0],row[1])

    @staticmethod
    def _retirements(inventory: RuntimeTrustInventory, resident: tuple[TrustEntry,...]) -> dict[tuple[str,str],int]:
        """Collect every earlier public credential, including allowlisted leaves and cumulative tombstones."""
        values = {("machine_certificate",fp):inventory.source_epoch for fp in inventory.allowlist}
        kinds = {
            TrustKind.RUNTIME_KEY:"runtime_key",TrustKind.RETIRED_KEY:"runtime_key",
            TrustKind.MACHINE_CERTIFICATE:"machine_certificate",TrustKind.RETIRED_CERTIFICATE:"machine_certificate",
            TrustKind.RETIRED_MACHINE_KEY:"machine_public_key",TrustKind.RETIRED_ISSUER_SERIAL:"machine_issuer_serial",
        }
        for row in (*resident,*inventory.entries):
            if row.kind in kinds:
                identities = [(kinds[row.kind],row.fingerprint)]
                if row.kind is TrustKind.MACHINE_CERTIFICATE:
                    identities += [("machine_public_key",row.leaf_key_fingerprint),
                                   ("machine_issuer_serial",row.issuer_serial_digest)]
                for identity in identities:
                    values[identity] = min(values.get(identity,row.epoch),row.epoch)
        if len(values)>INVENTORY_MAX_ENTRIES:
            raise OwnerRecoveryRequiredError()
        return values

    def reconcile(self, inventory: RuntimeTrustInventory, *, epoch: int, operation_uid: UUID,
                  digest: str, now: datetime) -> RuntimeRecoveryReceipt:
        """Hold until the earlier public authority is retired and its evidence committed."""
        resident = self.entries()
        resident_pass4 = self.pass4_capture(remaining=INVENTORY_MAX_ENTRIES-len(resident))
        if (epoch != inventory.source_epoch+1
                or inventory.recovery_operation_uid != operation_uid or now < inventory.captured_at
                or any(row.epoch is not None and row.epoch>inventory.source_epoch for row in resident)
                or inventory.restore_intent_uid is None and (resident != inventory.entries
                    or inventory.pass4 != resident_pass4)):
            raise OwnerRecoveryRequiredError()
        prior = {(row.kind,row.uid):row for row in resident}
        self._check_identity(inventory,prior)
        retirements = self._retirements(inventory,resident)
        reason = "database_restore" if inventory.restore_intent_uid else "owner_recovery"
        values = [dict(uid=uuid4(),kind=kind,fingerprint=fp,source_operation_uid=operation_uid,
                       source_epoch=old_epoch,retired_at=now,reason=reason)
                  for (kind,fp),old_epoch in sorted(retirements.items())]
        missing = sum((row.kind,row.uid) not in prior for row in inventory.entries)
        actual_pass4 = self.pass4_capture(remaining=INVENTORY_MAX_ENTRIES-len(resident),include_gaps=False)
        pass4 = plan_pass4_recovery(inventory.pass4,actual_pass4)
        gaps = json.loads(json.dumps({
            "manifest_heads":[asdict(row) for row in pass4.manifest_gaps],
            "verification_heads":[asdict(row) for row in pass4.verification_gaps],
        },default=str))
        modes = [
            {"uid":str(row.runtime_uid),"mode":row.mode,"version":row.version}
            for row, old in zip(pass4.modes,actual_pass4.modes,strict=True)
            if row.mode!=old.mode or row.version!=old.version
        ]
        with operation(self._db):
            for start in range(0,len(values),256):
                self._db.execute(insert(Tombstone).values(values[start:start+256]).on_conflict_do_nothing(
                    index_elements=(Tombstone.kind,Tombstone.fingerprint),
                ))
            self._retire(now)
            self._suspend(inventory,now)
            self._db.execute(insert(Recovery).values(uid=operation_uid,
                installation_uid=inventory.installation_uid,source_operation_uid=inventory.operation_uid,
                inventory_digest=digest,authority_epoch=epoch,recovered_at=now,missing_records=missing,pass4_gaps=gaps))
            if not self._db.scalar(text("SELECT public.lighthouse_reconcile_pass4(:uid,CAST(:modes AS jsonb))"),
                                   {"uid":operation_uid,"modes":json.dumps(modes)}):
                raise OwnerRecoveryRequiredError()
        return RuntimeRecoveryReceipt(operation_uid,digest,epoch,now,missing)

    @staticmethod
    def _check_identity(inventory: RuntimeTrustInventory, prior: dict) -> None:
        """Treat overlapping immutable identity disagreement as a recovery hold."""
        for row in inventory.entries:
            existing = prior.get((row.kind,row.uid))
            if existing is not None and (
                row.fingerprint,row.epoch,row.runtime_uid,row.machine_uid,row.leaf_key_fingerprint,row.issuer_serial_digest
            ) != (existing.fingerprint,existing.epoch,existing.runtime_uid,existing.machine_uid,
                  existing.leaf_key_fingerprint,existing.issuer_serial_digest):
                raise OwnerRecoveryRequiredError()

    def _retire(self, now: datetime) -> None:
        """Preserve all history while terminating only nonterminal authority."""
        self._db.execute(update(Lease).where(Lease.terminated_at.is_(None))
                         .values(terminated_at=now,termination_reason="owner_epoch_recovery"))
        self._db.execute(update(Challenge).where(Challenge.consumed_at.is_(None),Challenge.invalidated_at.is_(None))
                         .values(invalidated_at=now))
        self._db.execute(update(Operation).where(Operation.outcome.is_(None))
                         .values(outcome="revoked",resolved_at=now))
        self._db.execute(update(Transition).where(Transition.finished_at.is_(None))
                         .values(state="cancelled",finished_at=now))
        self._db.execute(update(Authorization).where(Authorization.revoked_at.is_(None),Authorization.consumed_at.is_(None))
                         .values(revoked_at=now))
        self._db.execute(update(Key).where(Key.state!="revoked").values(state="revoked",revoked_at=now))
        self._db.execute(update(Certificate).where(Certificate.state!="revoked").values(state="revoked",revoked_at=now))
        self._db.execute(update(Association).where(Association.ended_at.is_(None))
                         .values(ended_at=func.greatest(now,Association.started_at),close_reason="recovery"))

    def _suspend(self, inventory: RuntimeTrustInventory, now: datetime) -> None:
        """Preserve known retirement, and require explicit activation for all other identities."""
        retired = {kind:{r.uid for r in inventory.entries if r.kind is kind and r.state=="retired"}
                   for kind in (TrustKind.AGENT,TrustKind.RUNTIME,TrustKind.MACHINE)}
        agent_snapshot = {row.uid for row in inventory.entries if row.kind is TrustKind.AGENT}
        astate = case((Agent.uid.in_(retired[TrustKind.AGENT]),"retired"),
                      (~Agent.uid.in_(agent_snapshot) & (Agent.status=="retired"),"retired"),else_="suspended")
        self._db.execute(update(Agent).values(status=astate))
        self._db.execute(update(Runtime).values(
            fence_counter=Runtime.fence_counter+1,status=case(
                ((Runtime.status=="retired") | Runtime.uid.in_(retired[TrustKind.RUNTIME]),"retired"),
                else_="suspended",
            )))
        self._db.execute(update(Machine).where(Machine.status!="retired").values(
            status=case((Machine.uid.in_(retired[TrustKind.MACHINE]),"retired"),else_="suspended"),
            retired_at=case((Machine.uid.in_(retired[TrustKind.MACHINE]),
                             func.greatest(now,Machine.registered_at)),else_=None),
        ))

    def receipt(self, operation_uid: UUID) -> RuntimeRecoveryReceipt | None:
        """Return the original atomic recovery evidence, never a new operation."""
        with operation(self._db):
            row = self._db.scalar(select(Recovery).where(Recovery.uid==operation_uid))
            return None if row is None else RuntimeRecoveryReceipt(
                row.uid,row.inventory_digest,row.authority_epoch,row.recovered_at,row.missing_records,
            )

    def cutoff(self, epoch: int) -> datetime | None:
        """Return the database recovery cutoff for this generation."""
        with operation(self._db):
            return self._db.scalar(select(Recovery.recovered_at).where(Recovery.authority_epoch==epoch))
