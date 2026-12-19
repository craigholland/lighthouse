"""Exercise the published CLI against an editable copy of a full non-game engagement."""
import contextlib
import copy
import io
import json
import re
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pd

FIXTURES = Path(__file__).resolve().parent / "fixtures"
O, V, M, C = pd.TYPES
CRITERIA = "validation_criteria.criteria.value.0"
RISK = "risks_assumptions_and_unknowns.risks.value.0"
OPEN = {"value": None, "source": [], "status": "unresolved"}


class ProductDefinitionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "current"
        self.folder.mkdir()
        for p in FIXTURES.iterdir():
            if p.is_file():
                shutil.copyfile(p, self.folder / p.name)

    def call(self, *args, code=0, folder=None):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            status = pd.main([*map(str, args), "--dir", str(folder or self.folder)])
        self.assertEqual(status, code, stream.getvalue())
        return stream.getvalue()

    def json(self, name):
        return json.loads((self.folder / f"{name}.json").read_bytes())

    def save(self, name, doc):
        (self.folder / f"{name}.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8", newline="\n")

    def change(self, name, path, value):
        doc = self.json(name)
        prefix, _, key = path.rpartition(".")
        pd.at(doc, prefix)[key] = value
        self.save(name, doc)

    def checked(self, *args, code=0):
        return self.call("validate", "--records-only", *args, code=code)

    def snapshot(self, name):
        return shutil.copytree(self.folder, self.root / name)

    def render_publications(self, layout="people"):
        for name in pd.TYPES:
            path = self.folder / f"{name}.publication.md"
            if layout == "people":
                self.call("render", name, "--publication", path, "--output", path)
            else:
                pkg = pd.Package(self.folder)
                source = re.sub(r"(<!-- pd:(\w+)((?: [a-z_]+)*) -->)\n.*?(<!-- /pd -->)",
                                lambda m: m[1] + "\n" + pd.block(pkg, name, m[2], m[3].split(), layout=layout) + "\n" + m[4],
                                path.read_text(encoding="utf-8"), flags=re.S)
                path.write_text(source, encoding="utf-8", newline="\n")

    def test_complete_eight_file_package_and_all_operational_views(self):
        self.assertEqual(8, len(list(self.folder.iterdir())))
        self.assertIn("0 errors", self.call("validate"))
        for name in pd.TYPES:
            target = self.folder / f"{name}.md"
            self.call("render", name, "--output", target)
            self.assertIn("metadata.schema_version", target.read_text(encoding="utf-8"))
        self.assertIn("0 errors", self.call("validate"))
        (self.folder / "opportunity.publication.md").unlink()
        self.assertIn("missing opportunity.publication.md", self.call("validate", code=1))

    def test_draft_and_completed_intent_needs_an_owner_source(self):
        for stage in ("draft", "ready_for_owner_review", "completed"):
            self.change(C, "metadata.lifecycle_status", stage)
            self.checked()
            old = pd.at(self.json(C), CRITERIA + ".objective.source")
            self.change(C, CRITERIA + ".objective.source", [{"type": "runtime_analysis", "reference": "CPO"}])
            self.assertIn("objective.source", self.checked(code=1))
            self.change(C, CRITERIA + ".objective.source", old)

    def test_reserved_and_empirical_status_restrictions(self):
        for path in ("validation_objectives.primary_objective", CRITERIA + ".success_criteria",
                     CRITERIA + ".findings", CRITERIA + ".outcome", "validation_criteria.criteria",
                     "evaluation_and_next_steps.cpo_recommendation", "evaluation_and_next_steps.owner_decision"):
            with self.subTest(path=path):
                old = self.json(C)
                field = pd.at(old, path)
                self.change(C, path, {**field, "source": pd.at(old, CRITERIA + ".objective.source"),
                                      "status": "owner_stated"})
                self.checked(code=1)
                self.save(C, old)

    def test_qualified_and_unresolved_risk_never_become_bare_booleans(self):
        for query in ("OPA-RSK-001.owner_accepted.value", O + "." + RISK + ".owner_accepted.value"):
            decision = json.loads(self.call("show", query))
            self.assertIs(True, decision["owner_accepted"]["value"])
            self.assertIn("paper register", decision["owner_acceptance_scope"]["value"])
            self.assertTrue(decision["owner_acceptance_scope"]["source"])
        self.change(O, RISK + ".owner_accepted.value", False)
        self.checked()
        self.change(O, RISK + ".owner_acceptance_scope.value", "   ")
        self.checked(code=1)
        self.change(O, RISK + ".owner_accepted", OPEN)
        self.checked(code=1)
        self.change(O, RISK + ".owner_acceptance_scope", OPEN)
        self.checked()
        self.assertIn("OPA-RSK-001.owner_accepted", json.loads(self.call("show", "--decisions"))["due"])

    def test_lookup_connects_behavior_benefit_constraints_and_open_question(self):
        result = json.loads(self.call("show", "PV-BHV-001"))
        self.assertEqual("owner_stated", result["record"]["description"]["status"])
        self.assertIn("whom to ask", result["related_records"]["PV-CAP-001"]["intended_benefit"]["value"])
        self.assertIn("OPA-QST-001", json.dumps(result["product_context"]))
        self.assertIn("paper register", json.dumps(result["product_context"]))
        field = json.loads(self.call("show", O + ".problem_and_opportunity.current_context"))
        self.assertEqual("verified", field["status"])

    def test_stage_review_and_changed_decisions(self):
        before = self.snapshot("reviewed")
        self.change(M, "metadata.lifecycle_status", "ready_for_owner_review")
        self.change(M, "mvp_identity_and_context.mvp_name.status", "proposed")
        result = json.loads(self.call("show", "--decisions", "--against", before))
        key = "mvp_scope.mvp_identity_and_context.mvp_name"
        self.assertIn(key, result["due"])
        self.assertIn(key, result["changed"])
        self.assertIn("validation_criteria.evaluation_and_next_steps.owner_decision", result["open"])
        self.assertIn("OPA-RSK-001.owner_accepted", result["confirmed"]["risks"])
        full = json.loads(self.call("show", "--decisions", "--expand"))
        self.assertIn("VC-CRT-001.success_criteria", full["confirmed"])

    def test_scope_block_names_and_missing_vision_fallbacks(self):
        rendered = self.call("render", M, "--block", "scope")
        visible, trace = rendered.split("<details>", 1)
        self.assertEqual("- Confirm a key receipt · Included (confirmed by Owner)", visible.strip())
        self.assertIn("MS-SCP-001", trace)
        self.assertIn("PV-FTR-001", trace)
        original = self.json(V)
        self.change(V, "capabilities_functionality_and_experience.features.value", [])
        self.assertIn("- Feature name not supplied · Included", self.call("render", M, "--block", "scope"))
        self.save(V, original)
        (self.folder / "product_vision.json").unlink()
        fallback = self.call("render", M, "--block", "scope")
        self.assertIn("- Feature name not supplied · Included", fallback)
        self.assertIn("PV-FTR-001", fallback.split("<details>")[1])

    def test_previous_scope_format_validates_without_rewriting(self):
        path = self.folder / "mvp_scope.publication.md"
        for layout in pd.PRIOR_LAYOUTS:
            self.render_publications(layout)
            text = path.read_text(encoding="utf-8")
            if layout == "people_v1":
                self.assertIn("- Confirm a key receipt · included (confirmed by Owner)", text)
            else:
                feature = "PV-FTR-001" if layout == "id_only_scope" else "Confirm a key receipt (PV-FTR-001)"
                self.assertIn(f"- MS-SCP-001 · {feature} · included (confirmed by Owner) [1]", text)
            for newline in ("\n", "\r\n"):
                with self.subTest(layout=layout, newline=repr(newline)):
                    original = text.replace("\n", newline).encode()
                    path.write_bytes(original)
                    self.assertIn("0 errors", self.call("validate"))
                    self.assertEqual(original, path.read_bytes())

    def test_scope_formats_reject_changed_disposition_reference_and_citation(self):
        path = self.folder / "mvp_scope.publication.md"
        for layout in ("people", *pd.PRIOR_LAYOUTS):
            self.render_publications(layout)
            text = path.read_text(encoding="utf-8")
            start = text.index("<!-- pd:scope -->")
            end = text.index("<!-- /pd -->", start)
            scope = text[start:end]
            source = "Fictional library lead" if layout in ("people", "people_v1") else "[1]"
            disposition = " · Included " if layout == "people" else " · included "
            for old, new in ((disposition, " · Deferred "), ("PV-FTR-001", "PV-FTR-999"), (source, "Changed source")):
                with self.subTest(layout=layout, changed=old):
                    self.assertIn(old, scope)
                    path.write_text(text[:start] + scope.replace(old, new, 1) + text[end:], encoding="utf-8")
                    self.assertIn("stale scope block", self.call("validate", code=1))

    def test_open_review_labels_do_not_imply_deliberate_deferral(self):
        self.change(V, "product_identity_and_positioning.product_name", OPEN)
        result = json.loads(self.call("show", "--decisions"))
        self.assertNotIn("pending_by_design", result)
        self.assertEqual("Not yet decided.", result["open"]["product_vision.product_identity_and_positioning.product_name"])
        self.assertEqual("Awaiting evaluation", result["open"]["validation_criteria.evaluation_and_next_steps.owner_decision"])

    def test_plain_approval_renders_without_approval_conditions(self):
        self.change(M, "scope_review_and_owner_approval.scope_decision.value", "approved")
        doc = self.json(M)
        doc["scope_review_and_owner_approval"].pop("approval_conditions")
        self.save(M, doc)
        rendered = self.call("render", M, "--block", "decisions")
        self.assertIn("- Scope decision · Approved (confirmed by Owner)", rendered)
        self.assertNotIn("Approval conditions", rendered)
        path = self.folder / "mvp_scope.publication.md"
        self.render_publications()
        self.assertNotIn("Approval conditions", path.read_text(encoding="utf-8"))
        self.assertIn("0 errors", self.call("validate"))

    def test_conditional_approval_preserves_conditions_and_citations(self):
        expected = "- Approval conditions · Keep the paper register available throughout the pilot. (confirmed by Owner)"
        self.assertIn(expected, self.call("render", M, "--block", "decisions"))
        path = self.folder / "mvp_scope.publication.md"
        original = path.read_bytes()
        self.call("render", M, "--publication", path, "--output", path)
        self.assertEqual(original, path.read_bytes())

    def test_enum_labels_capitalize_only_the_first_letter_and_preserve_free_text(self):
        self.assertIn("- Investment decision · Proceed (confirmed by Owner)", self.call("render", O, "--block", "decisions"))
        self.assertIn("- Scope decision · Approved with conditions (confirmed by Owner)", self.call("render", M, "--block", "decisions"))
        self.assertIn("- Confirm a key receipt · Included (confirmed by Owner)", self.call("render", M, "--block", "scope"))
        prose = "keep the API_key visible and preserve its mixed CASE."
        self.change(V, "product_vision.vision_statement.value", prose)
        self.assertIn("- Product direction · " + prose + " (confirmed by Owner)", self.call("render", V, "--block", "decisions"))

    def test_pr9_layout_validates_without_rewriting_and_rejects_changed_decisions(self):
        self.render_publications("people_v1")
        paths = [self.folder / f"{name}.publication.md" for name in pd.TYPES]
        originals = {path: path.read_bytes() for path in paths}
        self.assertIn("- Investment decision · proceed (confirmed by Owner)", originals[paths[0]].decode())
        self.assertIn("- Scope decision · approved with conditions (confirmed by Owner)", originals[paths[2]].decode())
        self.assertIn("0 errors", self.call("validate"))
        self.assertEqual(originals, {path: path.read_bytes() for path in paths})
        path = self.folder / "mvp_scope.publication.md"
        source = path.read_text(encoding="utf-8")
        path.write_text(source.replace("Scope decision · approved with conditions", "Scope decision · rejected", 1), encoding="utf-8")
        self.assertIn("mvp_scope: stale decisions block", self.call("validate", code=1))

    def test_legacy_approval_conditions_validate_without_rewriting(self):
        self.change(M, "scope_review_and_owner_approval.scope_decision.value", "approved")
        doc = self.json(M)
        doc["scope_review_and_owner_approval"].pop("approval_conditions")
        self.save(M, doc)
        path = self.folder / "mvp_scope.publication.md"
        for layout in pd.PRIOR_LAYOUTS:
            self.render_publications(layout)
            text = path.read_text(encoding="utf-8")
            self.assertEqual(layout not in ("conditional_conditions", "people_v1"), "- Approval conditions · Open (unresolved)" in text)
            for newline in ("\n", "\r\n"):
                with self.subTest(layout=layout, newline=repr(newline)):
                    original = text.replace("\n", newline).encode()
                    path.write_bytes(original)
                    self.assertIn("0 errors", self.call("validate"))
                    self.assertEqual(original, path.read_bytes())

    def test_decision_formats_reject_changed_decisions_conditions_risks_and_citations(self):
        for conditional in (False, True):
            self.change(M, "scope_review_and_owner_approval.scope_decision.value",
                        "approved_with_conditions" if conditional else "approved")
            for layout in ("people", *pd.PRIOR_LAYOUTS):
                self.render_publications(layout)
                decision = " · Approved" if layout == "people" else " · approved"
                for name, changes in ((M, [(decision, " · Rejected"), ("Fictional library lead", "Changed source")]),
                                      (O, [("Accepted (confirmed by Owner)", "Declined (confirmed by Owner)"),
                                           ("Keep the paper register", "Remove the paper register")])):
                    path = self.folder / f"{name}.publication.md"
                    text = path.read_text(encoding="utf-8")
                    start, end = text.index("<!-- pd:decisions -->"), text.index("<!-- /pd -->")
                    if name == M and (conditional or layout in ("named_scope", "id_only_scope")):
                        changes.append(("throughout the pilot", "only on Mondays"))
                    for old, new in changes:
                        with self.subTest(conditional=conditional, layout=layout, document=name, changed=old):
                            self.assertIn(old, text[start:end])
                            path.write_text(text[:start] + text[start:end].replace(old, new, 1) + text[end:], encoding="utf-8")
                            self.assertIn(f"{name}: stale decisions block", self.call("validate", code=1))

    def test_completed_documents_warn_for_reserved_proposals_only(self):
        fields = {O: "owner_objectives.primary_objective", V: "product_identity_and_positioning.product_name",
                  M: "mvp_objectives.primary_objective", C: "validation_objectives.supporting_objectives"}
        for name, field in fields.items():
            with self.subTest(document=name):
                original = self.json(name)
                self.addCleanup(self.save, name, original)
                if name == C:
                    self.change(name, field, {**pd.at(original, "validation_objectives.primary_objective"),
                                              "value": ["Preserve an attributable observation for each handoff."]})
                self.change(name, "metadata.lifecycle_status", "completed")
                self.change(name, field + ".status", "proposed")
                msg = self.checked()
                self.assertIn(f"WARNING  {name}: completed with Owner proposals not yet put to the Owner: {field}", msg)
                self.change(name, "metadata.lifecycle_status", "ready_for_owner_review")
                self.assertNotIn(f"WARNING  {name}: completed with Owner proposals", self.checked())
                self.save(name, original)
        self.change(M, "metadata.lifecycle_status", "completed")
        self.change(M, "mvp_objectives.vision_alignment", self.json(M)["mvp_objectives"]["primary_objective"])
        self.change(M, "mvp_objectives.vision_alignment.status", "proposed")
        self.assertNotIn("completed with Owner proposals", self.checked())

    def test_completed_document_can_leave_reserved_decisions_unresolved(self):
        self.change(M, "metadata.lifecycle_status", "completed")
        self.change(M, "mvp_objectives.primary_objective.status", "proposed")
        self.change(M, "mvp_identity_and_context.release_intent.status", "proposed")
        warning = "WARNING  mvp_scope: completed with Owner proposals not yet put to the Owner: "
        self.assertIn(warning + "mvp_identity_and_context.release_intent, mvp_objectives.primary_objective", self.checked())
        self.change(M, "mvp_objectives.primary_objective", OPEN)
        self.change(M, "mvp_identity_and_context.release_intent", OPEN)
        self.assertNotIn("completed with Owner proposals", self.checked())

    def test_human_decisions_label_open_risks_and_preserve_proposed_standing(self):
        self.change(O, RISK + ".owner_accepted", OPEN)
        self.change(O, RISK + ".owner_acceptance_scope", OPEN)
        visible, trace = self.call("render", O, "--block", "decisions").split("<details>", 1)
        self.assertIn("- An outage could hide the holder.", visible)
        self.assertIn("  - Owner decision · Not yet decided · Scope · Not yet decided", visible)
        self.assertNotIn("OPA-RSK", visible)
        self.assertNotRegex(visible, r"\[\d+(?:, \d+)*\]|\(unresolved\)|\bOpen\b")
        self.assertIn("OPA-RSK-001.owner_accepted", trace)
        self.change(M, "scope_review_and_owner_approval.scope_decision.status", "proposed")
        self.assertIn("(proposed for Owner)", self.call("render", M, "--block", "decisions"))

    def test_collapsed_sources_link_locators_and_withhold_cpo_notes(self):
        self.change(O, RISK + ".owner_accepted.source", [
            {"type": "owner_conversation", "reference": "evidence/interview.jsonl#O016", "title": "Owner risk decision"}])
        self.change(O, RISK + ".risk_description.source", [
            {"type": "external_research", "reference": "https://example.invalid/reference(a)", "title": "Outage research"}])
        self.change(O, RISK + ".potential_response.source", [
            {"type": "runtime_derivation", "description": "Private drafting direction", "reference": "Internal analysis locator"}])
        self.render_publications()
        rendered = self.call("render", O, "--block", "decisions")
        visible, trace = rendered.split("<details>", 1)
        self.assertNotIn("Owner risk decision", visible)
        self.assertIn("[Owner risk decision](evidence/interview.jsonl#O016)", trace)
        self.assertIn("[Outage research](https://example.invalid/reference%28a%29)", trace)
        self.assertIn("CPO analysis", trace)
        self.assertNotIn("Private drafting direction", rendered)
        self.assertNotIn("Internal analysis locator", rendered)
        self.change(O, RISK + ".potential_response.source.0.description", "Changed private drafting direction")
        changed = self.call("render", O, "--block", "decisions")
        self.assertEqual(visible, changed.split("<details>", 1)[0])
        self.assertIn("opportunity: stale decisions block", self.call("validate", code=1))

    def test_revision_is_one_visible_line_with_exact_metadata_in_comments(self):
        pkg = pd.Package(self.folder)
        rendered = self.call("render", V, "--block", "revision")
        visible = re.sub(r"<!--.*?-->", "", rendered, flags=re.S).strip()
        self.assertEqual("Based on: Opportunity (updated 2026-01-12) · Product Vision (updated 2026-01-12)", visible)
        for name in (O, V):
            self.assertIn(pkg.docs[name]["metadata"]["document_id"], rendered)
            self.assertIn(pkg.docs[name]["metadata"]["updated_at"], rendered)
            self.assertIn("sha256:" + pkg.hashes[name], rendered)
            self.assertNotIn(pkg.hashes[name], visible)
        path = self.folder / "product_vision.publication.md"
        text = path.read_text(encoding="utf-8")
        self.assertIn(pkg.hashes[V], text)
        path.write_text(text.replace(pkg.hashes[V], "0" * 64), encoding="utf-8")
        self.assertIn("product_vision: stale revision block", self.call("validate", code=1))

    def test_owner_conversation_can_leave_a_risk_open(self):
        source = {"type": "owner_conversation", "reference": "evidence/interview.jsonl#O016"}
        self.change(O, RISK + ".owner_accepted", {**OPEN, "source": [source]})
        self.change(O, RISK + ".owner_acceptance_scope", OPEN)
        key = "OPA-RSK-001.owner_accepted"
        result = json.loads(self.call("show", "--decisions"))
        self.assertEqual("Left open by Owner", result["open"][key])
        self.assertNotIn(key, result["due"])
        expanded = json.loads(self.call("show", "--decisions", "--expand"))
        self.assertEqual([source], expanded["open"][key]["field"]["source"])
        for unconfirmed_source in ({"type": "runtime_analysis", "reference": "CPO inference"},
                                   {"type": "owner_conversation", "title": "Conversation without a locator"}):
            self.change(O, RISK + ".owner_accepted.source", [unconfirmed_source])
            self.assertIn(key, json.loads(self.call("show", "--decisions"))["due"])

    def test_empty_publication_and_unedited_blueprint_need_authored_prose(self):
        path = self.folder / "opportunity.publication.md"
        original = path.read_text(encoding="utf-8")
        path.write_text(original[original.index("## Recorded decision"):], encoding="utf-8")
        self.assertIn("authored prose", self.call("validate", code=1))
        blueprint = pd.METHOD / O / "publication_template.md"
        shutil.copyfile(blueprint, path)
        self.call("render", O, "--publication", path, "--output", path)
        self.assertIn("authored prose", self.call("validate", code=1))

    def test_operational_view_compares_each_position(self):
        path = self.folder / "opportunity.md"
        self.call("render", O, "--output", path)
        text = path.read_text(encoding="utf-8")
        start = text.index("**risks_assumptions_and_unknowns.risks[OPA-RSK-001].owner_accepted**")
        path.write_text(text[:start] + text[start:].replace('"value": true', '"value": false', 1), encoding="utf-8")
        self.assertIn("operational field", self.call("validate", code=1))

    def test_revision_and_decision_blocks_checked_at_their_location(self):
        path = self.folder / "opportunity.publication.md"
        original = path.read_text(encoding="utf-8")
        path.write_text(original.replace("Accepted (confirmed by Owner)", "Declined (confirmed by Owner)"), encoding="utf-8")
        self.assertIn("stale decisions", self.call("validate", code=1))
        path.write_text(original, encoding="utf-8")
        self.change(O, "metadata.updated_at", "2026-01-14T00:00:00Z")
        self.assertIn("stale revision", self.call("validate", code=1))
        self.call("render", O, "--publication", path, "--output", path)
        self.assertTrue(path.read_text(encoding="utf-8").startswith(original.split("<!-- pd:decisions -->")[0]))

    def test_additional_cited_source_and_authored_bytes(self):
        path = self.folder / "product_vision.publication.md"
        old = path.read_bytes().replace(b"\n", b"\r\n")
        path.write_bytes(old)
        self.call("render", V, "--publication", path, "--output", path)
        self.assertEqual(old, path.read_bytes())
        self.change(M, "metadata.updated_at", "2026-01-13T00:00:00Z")
        self.assertIn("product_vision: stale revision", self.call("validate", code=1))

    def test_malformed_duplicate_and_missing_blocks(self):
        path = self.folder / "mvp_scope.publication.md"
        original = path.read_text(encoding="utf-8")
        for broken in (original.replace("<!-- pd:scope -->", "<!-- pd:wrong -->"),
                       original + "\n<!-- pd:scope -->\n<!-- /pd -->\n",
                       original + "\n<!-- pd:broken\n",
                       original.replace("<!-- /pd -->", "", 1)):
            path.write_text(broken, encoding="utf-8")
            self.call("validate", code=1)

    def test_invalid_document_identity_reference_and_date(self):
        self.change(M, "metadata.related_documents.1.document_id", "OTHER-VISION")
        self.assertIn("incorrect related document", self.checked(code=1))
        self.change(M, "metadata.related_documents.1.document_id", self.json(V)["metadata"]["document_id"])
        self.change(M, "mvp_scope_selection.scope_decisions.value.0.source_feature_ref.value", "PV-FTR-998")
        self.assertIn("specifically related", self.checked(code=1))
        self.change(M, "metadata.updated_at", "2026-02-31T12:00:00Z")
        self.assertIn("date-time", self.checked(code=1))

    def test_duplicate_feature_and_wrong_typed_id(self):
        doc = self.json(M)
        rows = pd.at(doc, "mvp_scope_selection.scope_decisions.value")
        rows.append({**rows[0], "id": "MS-SCP-002"})
        self.save(M, doc)
        self.assertIn("duplicate source_feature_ref", self.checked(code=1))
        self.change(M, "mvp_scope_selection.scope_decisions.value.1.source_feature_ref.value", "PV-CAP-001")
        self.assertIn("source_feature_ref", self.checked(code=1))

    def test_uncovered_high_assumption_warns_without_rejecting(self):
        self.change(C, CRITERIA + ".related_record_refs.value", ["MS-SCP-001"])
        self.assertIn("WARNING  OPA-ASM-001", self.checked())

    def test_first_outcome_and_reset_preserve_threshold_history(self):
        initial = self.snapshot("initial")
        self.change(C, CRITERIA + ".success_criteria.value", "Two of three.")
        self.assertNotIn("success criteria changed", self.checked("--against", initial))
        self.change(C, CRITERIA + ".outcome", {"value": "partially_satisfied", "status": "assessed",
                     "source": [{"type": "runtime_analysis", "reference": "Field notes, evaluation 1"}]})
        self.change(C, CRITERIA + ".findings", {"value": "Two named the holder.", "status": "assessed",
                     "source": [{"type": "runtime_analysis", "reference": "Field notes, evaluation 1"}]})
        observed = self.snapshot("first-outcome")
        self.assertIn("earlier outcome recorded=False", self.checked("--against", initial))
        self.change(C, CRITERIA + ".outcome", OPEN)
        reset = self.snapshot("reset")
        self.change(C, CRITERIA + ".success_criteria.value", "One of three.")
        msg = self.checked("--against", initial, "--against", observed, "--against", reset)
        self.assertIn("earlier outcome recorded=True", msg)
        self.assertIn("One of three.", msg)

    def test_material_upstream_change_and_unrelated_metadata(self):
        prior = self.snapshot("approved")
        self.change(V, "metadata.updated_at", "2026-01-18T08:00:00Z")
        self.assertNotIn("reconsider approved scope", self.checked("--against", prior))
        self.change(V, "capabilities_functionality_and_experience.behaviors.value.0.expected_response.value", "Switch immediately.")
        self.assertIn("reconsider approved scope", self.checked("--against", prior))

    def test_feature_retirement_and_reintroduction(self):
        features = "capabilities_functionality_and_experience.features.value"
        original = self.json(V)
        extra = copy.deepcopy(pd.at(original, features)[0])
        extra.update(id="PV-FTR-009")
        self.change(V, features, [*pd.at(original, features), extra])
        prior = self.snapshot("existing-feature")
        self.save(V, original)
        removed = self.snapshot("retired")
        self.assertIn("PV-FTR-009: record retired", self.checked("--against", prior))
        shutil.copyfile(prior / "product_vision.json", self.folder / "product_vision.json")
        self.assertIn("retired identifier reappeared", self.checked("--against", prior, "--against", removed))

    def test_optional_opportunity_dependencies_and_supported_partial_draft(self):
        doc = self.json(O)
        doc["metadata"].pop("related_documents")
        self.save(O, doc)
        self.checked()
        self.call("render", O, "--block", "revision")
        single = self.root / "partial"
        single.mkdir()
        shutil.copyfile(self.folder / "product_vision.json", single / "product_vision.json")
        msg = self.call("validate", "--partial", "--records-only", folder=single)
        self.assertIn("related document KEYDESK-1", msg)

    def test_two_risks_have_independent_decisions_and_sources(self):
        doc = self.json(O)
        risk = copy.deepcopy(pd.at(doc, RISK))
        risk["id"] = "OPA-RSK-002"
        risk["owner_accepted"]["value"] = False
        risk["owner_acceptance_scope"]["value"] = "No unstaffed pilot is accepted."
        pd.at(doc, "risks_assumptions_and_unknowns.risks.value").append(risk)
        self.save(O, doc)
        self.checked()
        risks = json.loads(self.call("show", "--decisions"))["confirmed"]["risks"]
        self.assertIs(True, risks["OPA-RSK-001.owner_accepted"]["owner_accepted"]["value"])
        self.assertIs(False, risks["OPA-RSK-002.owner_accepted"]["owner_accepted"]["value"])
        self.change(O, RISK + ".owner_acceptance_scope.source", [{"type": "runtime_analysis", "reference": "CPO alone"}])
        self.assertIn("owner_acceptance_scope.source", self.checked(code=1))

    def test_dependency_coverage_and_vision_disposition(self):
        doc = self.json(V)
        group = doc["capabilities_functionality_and_experience"]
        prototype = pd.at(doc, "product_vision.vision_statement")
        def field(value, status="assessed"):
            return {**prototype, "value": value, "status": status}
        cap = copy.deepcopy(group["capabilities"]["value"][0])
        cap["id"] = "PV-CAP-002"
        group["capabilities"]["value"].append(cap)
        group["capability_relationships"] = field([{
            "id": "PV-REL-001", "source_capability_ref": field("PV-CAP-001"),
            "relationship_type": field("depends_on"), "target_capability_ref": field("PV-CAP-002"),
            "description": field("A staffed fallback is needed.")
        }])
        coverage = {"id": "PV-COV-001", "area_type": field("feature"), "area_ref": field("PV-FTR-001"),
                    "area_name": field("Key receipt"), "exploration_status": field("explored"),
                    "detail_level": field("functional"), "vision_disposition": field("intentionally_deferred", pd.CONFIRMED),
                    "notes": field("Check the conflict with the pilot shortlist.")}
        doc["discovery_coverage_and_detail"]["discovery_coverage"] = field([coverage], "verified")
        self.save(V, doc)
        msg = self.checked()
        self.assertIn("without an included feature", msg)
        self.assertIn("Vision disposition", msg)

    def test_historical_scalar_check_is_local_to_the_risk(self):
        pkg = pd.Package(FIXTURES / "v0.2.0")
        marker = "<!-- Field: risks_assumptions_and_unknowns.risks.value[0].owner_accepted -->"
        messages = []
        body = marker + "\n\nfalse\n\n**Status:** " + f"`{pd.CONFIRMED}`"
        pd.check_legacy_fields(pkg, O, body, lambda level, msg: messages.append(msg))
        self.assertTrue(any(RISK + ".owner_accepted:" in msg for msg in messages))
        messages.clear()
        pd.check_legacy_fields(pkg, O, body.replace("false", "true"), lambda level, msg: messages.append(msg))
        self.assertFalse(any(RISK + ".owner_accepted:" in msg for msg in messages))

    def test_retargeted_selection_keeps_its_old_meaning(self):
        prior = self.snapshot("pilot")
        features = "capabilities_functionality_and_experience.features.value"
        rows = pd.at(self.json(V), features)
        rows.append({**rows[0], "id": "PV-FTR-002"})
        self.change(V, features, rows)
        self.change(M, "mvp_scope_selection.scope_decisions.value.0.source_feature_ref.value", "PV-FTR-002")
        self.assertIn("stable scope decision retargeted", self.checked("--against", prior, code=1))

    def test_all_bundled_legacy_schemas_match_the_pinned_sources(self):
        for name in pd.TYPES:
            with self.subTest(name=name):
                validator = pd.schema("0.2.0", name, None)
                validator.check_schema(validator.schema)

    def test_legacy_read_with_pinned_schema_and_export(self):
        old = FIXTURES / "v0.2.0"
        result = json.loads(self.call("show", "OPA-RSK-001.owner_accepted", folder=old))
        self.assertIs(True, result["owner_accepted"]["value"])
        self.assertIn("Unstructured", result["owner_acceptance_scope"])
        self.call("validate", "--partial", "--records-only", folder=old)
        export = self.root / "export"
        for name in pd.LEGACY:
            target = export / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((pd.LEGACY_DIR / name).read_bytes().replace(b"\n", b"\r\n"))
        self.call("validate", "--partial", "--records-only", "--schema-dir", export, folder=old)
        pd.schema.cache_clear()
        (export / "common.schema.json").write_bytes(b"{}")
        self.assertIn("pinned", self.call("validate", "--partial", "--records-only", "--schema-dir", export, folder=old, code=1))
        pd.schema.cache_clear()
        with patch.object(pd, "LEGACY_DIR", self.root / "missing"):
            self.assertIn("schemas unavailable", self.call("validate", "--partial", "--records-only", folder=old, code=2))
        pd.schema.cache_clear()


if __name__ == "__main__":
    unittest.main()
