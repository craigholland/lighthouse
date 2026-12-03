"""Persist capability manifests via the narrow, exact Owner SQL mutation."""

from uuid import UUID, uuid4

from sqlalchemy import and_, select, text, tuple_
from sqlalchemy.orm import Session

from src.backend.domain.runtime_capability_manifest import CapabilityEvidenceReceipt, CapabilityPublication, ManifestSubject
from src.backend.infrastructure.database.models.capability_records import CAPABILITY_MANIFESTS, CAPABILITY_REVISIONS, CAPABILITY_VERIFICATIONS
from src.backend.infrastructure.database.repositories._operations import operation


class SqlCapabilityManifests:
    """Use the request-owned database session and no direct table write grants."""

    def __init__(self, db: Session) -> None:
        """Retain the session scoped to the protected Owner write."""
        self._db = db

    def publish(self, subject: ManifestSubject, uid: UUID, operation_uid: UUID, raw: bytes,
                canonical_document: bytes) -> CapabilityPublication | None:
        """Apply one exact compare-and-set, then read the immutable public receipt."""
        with operation(self._db):
            revision_uid = self._db.scalar(text(
                "SELECT public.lighthouse_publish_capability_manifest("
                ":kind, :subject, :operation, :raw, :document, :aggregate, :revision)"
            ), dict(kind=subject.value, subject=uid, operation=operation_uid, raw=raw, document=canonical_document,
                    aggregate=uuid4(), revision=uuid4()))
            if revision_uid is None:
                return None
            return self.receipt(operation_uid)

    def receipt(self, operation_uid: UUID) -> CapabilityPublication | None:
        """Read one exact committed operation, without renewing Owner authority."""
        table = CAPABILITY_REVISIONS.c
        with operation(self._db):
            row = self._db.execute(select(table.manifest_uid, table.uid, table.ordinal, table.digest, table.owner_uid,
                table.owner_operation_uid, table.accepting_epoch, table.recorded_at
            ).where(table.owner_operation_uid == operation_uid)).one_or_none()
            return None if row is None else CapabilityPublication(*row)


    def append_evidence(self, revision_uid: UUID, operation_uid: UUID, raw: bytes, *,
                        withdraw: bool) -> CapabilityEvidenceReceipt | None:
        """Append only through the current exact-grant function; never mutate history."""
        with operation(self._db):
            uid = self._db.scalar(text(
                "SELECT public.lighthouse_append_capability_verification(:revision, :operation, :body, :uid, :withdraw)"
            ), dict(revision=revision_uid, operation=operation_uid, body=raw, uid=uuid4(), withdraw=withdraw))
            return None if uid is None else self.evidence_receipt(operation_uid)

    def evidence_receipt(self, operation_uid: UUID) -> CapabilityEvidenceReceipt | None:
        """Read the public identifiers and outcome of the exact committed operation."""
        table = CAPABILITY_VERIFICATIONS.c
        with operation(self._db):
            row = self._db.execute(select(table.uid, table.revision_uid, table.record_kind, table.previous_uid,
                table.owner_uid, table.owner_operation_uid, table.accepting_epoch, table.recorded_at, table.outcome
            ).where(table.owner_operation_uid == operation_uid)).one_or_none()
            return None if row is None else CapabilityEvidenceReceipt(*row)


    def current(self, subject: ManifestSubject, uid: UUID, authority_epoch: int) -> dict | None:
        """Read the current scoped declaration; previous Owner acceptance is never refreshed."""
        m, r = CAPABILITY_MANIFESTS.c, CAPABILITY_REVISIONS.c
        subject_filter = (m.runtime_uid == uid if subject is ManifestSubject.RUNTIME
                          else and_(m.agent_uid == uid, m.runtime_uid.is_(None)))
        query = select(m.uid.label("manifest_uid"), m.agent_uid, m.runtime_uid, m.high_water,
                       m.confirmed_epoch, r.uid.label("revision_uid"), r.document, r.digest.label("document_digest"),
                       r.recorded_at, r.owner_uid, r.owner_operation_uid).select_from(CAPABILITY_MANIFESTS).join(
                           CAPABILITY_REVISIONS, r.uid == m.revision_uid,
                       ).where(subject_filter)
        with operation(self._db):
            row = self._db.execute(query).mappings().one_or_none()
            if row is None:
                return None
            return dict(row) | {"document_digest":row["document_digest"].hex(), "confirmed": row["confirmed_epoch"] == authority_epoch}

    def revision_history(self, manifest_uid: UUID, before: UUID | None) -> dict | None:
        """Return up to 128 revisions with an exact scoped cursor, or None if absent."""
        m, r = CAPABILITY_MANIFESTS.c, CAPABILITY_REVISIONS.c
        with operation(self._db):
            if self._db.scalar(select(m.uid).where(m.uid == manifest_uid)) is None:
                return None
            query = select(r.uid, r.ordinal, r.document, r.digest, r.recorded_at, r.owner_uid,
                           r.owner_operation_uid, r.accepting_epoch).where(r.manifest_uid == manifest_uid)
            if before is not None:
                ordinal = self._db.scalar(select(r.ordinal).where(r.uid == before, r.manifest_uid == manifest_uid))
                if ordinal is None:
                    return None
                query = query.where(r.ordinal < ordinal)
            rows = self._db.execute(query.order_by(r.ordinal.desc()).limit(129)).mappings().all()
            return {"items":[dict(row) | {"digest":row["digest"].hex()} for row in rows[:128]],
                    "before":rows[127]["uid"] if len(rows)>128 else None}

    def verification_history(self, revision_uid: UUID, before: UUID | None, authority_epoch: int) -> dict | None:
        """Return bounded scoped evidence, distinguishing latest and current acceptance."""
        m, r, v = CAPABILITY_MANIFESTS.c, CAPABILITY_REVISIONS.c, CAPABILITY_VERIFICATIONS.c
        child = CAPABILITY_VERIFICATIONS.alias("successor")
        with operation(self._db):
            head = self._db.execute(select(m.revision_uid, m.confirmed_epoch).select_from(
                CAPABILITY_REVISIONS).join(CAPABILITY_MANIFESTS, m.uid == r.manifest_uid).where(
                    r.uid == revision_uid,
                )).one_or_none()
            if head is None:
                return None
            current_revision = head.revision_uid == revision_uid and head.confirmed_epoch == authority_epoch
            is_latest = ~select(child.c.uid).where(child.c.previous_uid == v.uid).exists()
            query = select(v.uid, v.record_kind, v.previous_uid, v.capability, v.claim_kind, v.profile, v.criterion_digest,
                           v.scope_digest, v.outcome, v.tested_at, v.report, v.withdrawal_reason, v.recorded_at,
                           v.owner_uid, v.owner_operation_uid, v.accepting_epoch, is_latest.label("latest")
                           ).where(v.revision_uid == revision_uid)
            if before is not None:
                cursor = self._db.execute(select(v.recorded_at, v.uid).where(
                    v.uid == before, v.revision_uid == revision_uid,
                )).one_or_none()
                if cursor is None:
                    return None
                query = query.where(tuple_(v.recorded_at, v.uid) < tuple_(*cursor))
            rows = self._db.execute(query.order_by(v.recorded_at.desc(), v.uid.desc()).limit(129)).mappings().all()
            return {"items":[_evidence_view(row, current_revision, authority_epoch) for row in rows[:128]],
                    "before":rows[127]["uid"] if len(rows)>128 else None}


def _evidence_view(row, current_revision: bool, authority_epoch: int) -> dict:
    """Never turn a historical or unobserved criterion into current availability."""
    if not row["latest"] or not current_revision or row["accepting_epoch"] != authority_epoch:
        status = "historical"
    elif row["record_kind"] == "acceptance_withdrawal":
        status = "withdrawn"
    elif row["profile"] != "manifest_structure_v1":
        status = "inconclusive"
    else:
        status = "applicable" if row["outcome"] == "passed" else row["outcome"]
    return dict(row) | {"criterion_digest":row["criterion_digest"].hex(), "scope_digest":row["scope_digest"].hex(),
                        "applicability":status}
