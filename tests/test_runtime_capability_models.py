"""Validate capability scope and input provenance without native or live activity."""

from datetime import UTC, datetime
import unittest
from uuid import uuid4

from pydantic import ValidationError

from src.backend.services.models.runtime_capabilities import CapabilityDocumentInput, CapabilityPublicationInput, PublicEvidenceReport


class CapabilityModelTests(unittest.TestCase):
    """A supplied observation or report never supplies Owner authority."""

    def test_publication_binds_document_and_head_without_coercion(self):
        claim = {"name": "heartbeat", "kind": "integration", "description": "Heartbeat", "source_kind": "owner",
                 "implementation_source": "fixture.v1", "sample_uid": None}
        document = CapabilityDocumentInput(version=1, claims=[claim])
        bindings = {"expected_revision_uid": None, "expected_high_water": 0, "document": document,
                    "document_digest": document.digest().hex()}
        self.assertEqual(CapabilityPublicationInput(**bindings).document, document)
        for invalid in ({"version": True, "claims": [claim]}, {"version": 1, "claims": [claim, claim]},
                        {"version": 1, "claims": [claim | {"source_kind": "adapter"}]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                CapabilityDocumentInput.model_validate(invalid)
        for extra in ({"expected_high_water": 2}, {"document_digest": "0"*64}, {"owner_uid": uuid4()}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                CapabilityPublicationInput(**(bindings | extra))

    def test_report_rejects_injected_authority_external_urls_and_inexact_factors(self):
        report = dict(capability="heartbeat", claim_kind="integration", profile="manifest_structure_v1",
                      criterion="document_v1", criterion_version="version1", criterion_digest="a"*64,
                      outcome="passed", implementation_source="fixture.v1", reference="result:17",
                      evidence_digest="b"*64, digest_source="measured", evidence_run_uid=uuid4(),
                      producer="Fixture", verifier="Reviewer", tested_at=datetime(2026, 12, 3, tzinfo=UTC), factors={})
        self.assertEqual(PublicEvidenceReport(**report).reference, "result:17")
        for extra in ({"accepting_owner_uid": uuid4()}, {"reference": "https://example.invalid/trace"},
                      {"factors": {"accepting_epoch": "4"}}, {"profile": "environment_snapshot_v1"}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                PublicEvidenceReport(**(report | extra))
