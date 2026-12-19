"""Inspect, validate and render a Lighthouse Product Definition package."""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

METHOD = Path(__file__).resolve().parents[1]
TYPES = {
    "opportunity": "product_opportunity_assessment",
    "product_vision": "product_vision_and_pr_faq",
    "mvp_scope": "mvp_scope_and_non_goals",
    "validation_criteria": "validation_plan_and_decision_criteria",
}
LEGACY_DIR = METHOD / "tools" / "schemas" / "v0.2.0"
LEGACY = {
    "common.schema.json": "ea38b1abd69da259e0f0f7738fda1bb10fa96833",
    "opportunity/schema.json": "766c1afa5becfb9f2edda00c223754f1ae9bc45f",
    "product_vision/schema.json": "10d811b7dd08dd0bfa3dc138a23d050906f38287",
    "mvp_scope/schema.json": "dfc017b1cf075aafc2edfc8d0c37a689dee15978",
    "validation_criteria/schema.json": "0f657c71c0f8212264c98bee88f26af5876f0d1c",
}
CONFIRMED = "owner_confirmed_decision"
OWNER = {"owner_supplied_document", "owner_conversation"}
RECORD_ID = re.compile(r"(?:OPA|PV|MS|VC)-[A-Z]+-\d{3,}")
AREA = dict(capability="CAP", feature="FTR", behavior="BHV", workflow="WKF",
            use_case="USE", interaction_pattern="INT", principle="PRI")
FORMATS = FormatChecker()


@FORMATS.checks("date-time", raises=ValueError)
def timestamp(value):
    if not isinstance(value, str):
        return True
    if not re.fullmatch(r"\d{4}-\d\d-\d\d[Tt]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-](?:[01]\d|2[0-3]):[0-5]\d)", value):
        return False
    return instant(value) is not None


def instant(value):
    return datetime.fromisoformat(value.upper().replace("Z", "+00:00"))


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def read_json(data):
    return json.loads(data, object_pairs_hook=unique_object)


class MissingHistory(ValueError):
    pass


@lru_cache(maxsize=None)
def schema(version, name, legacy_dir):
    def get(path):
        if version == "0.3.0":
            return read_json((METHOD / path).read_bytes())
        if version != "0.2.0":
            raise ValueError(f"unsupported schema version {version!r}")
        source = (legacy_dir or LEGACY_DIR) / path
        try:
            data = source.read_bytes().replace(b"\r\n", b"\n")
        except OSError as exc:
            raise MissingHistory(f"v0.2.0 schemas unavailable at {source}. Supply --schema-dir.") from exc
        header = f"blob {len(data)}\0".encode()
        if hashlib.sha1(header + data).hexdigest() != LEGACY[path]:
            raise ValueError(f"{path} differs from the pinned v0.2.0 schema")
        return read_json(data)

    common = get("common.schema.json")
    registry = Registry().with_resource(common["$id"], Resource.from_contents(common))
    return Draft202012Validator(get(f"{name}/schema.json"), registry=registry, format_checker=FORMATS)


def val(row, name, default=None):
    return row.get(name, {}).get("value", default)


def at(data, path):
    for key in path.split("."):
        data = data[int(key)] if isinstance(data, list) else data[key]
    return data


def walk(data, path=""):
    yield path, data
    if isinstance(data, dict):
        children = ((k, v) for k, v in data.items() if k != "source")
    elif isinstance(data, list):
        children = enumerate(data)
    else:
        return
    for key, child in children:
        yield from walk(child, f"{path}.{key}" if path else str(key))


def refs(record):
    for path, field in walk(record):
        if isinstance(field, dict) and path.rsplit(".", 1)[-1].endswith(("_ref", "_refs")):
            values = field.get("value")
            for target in values if isinstance(values, list) else [values]:
                if isinstance(target, str) and RECORD_ID.fullmatch(target):
                    yield path, target


class Package:
    def __init__(self, folder):
        self.folder = folder
        self.docs, self.hashes, self.index = {}, {}, {}
        self.duplicates = []
        for name in TYPES:
            file = folder / f"{name}.json"
            if file.exists():
                raw = file.read_bytes()
                doc = read_json(raw)
                if not isinstance(doc, dict) or not isinstance(doc.get("metadata"), dict):
                    raise ValueError(f"{file}: expected an object with metadata")
                self.docs[name] = doc
                self.hashes[name] = hashlib.sha256(raw).hexdigest()
                for path, row in walk(doc):
                    if isinstance(row, dict) and isinstance(row.get("id"), str):
                        rid = row["id"]
                        if rid in self.index:
                            self.duplicates.append(rid)
                        self.index[rid] = (name, path, row)
        if not self.docs:
            raise ValueError(f"{folder}: no canonical Product Definition files found")

    def records(self, name, prefix):
        return [r for i, (n, _, r) in self.index.items() if n == name and i.startswith(prefix + "-")]

    def linked(self, name, target):
        if target == name:
            return True
        links = self.docs[name]["metadata"].get("related_documents", [])
        if target not in self.docs:
            return False
        identity = self.docs[target]["metadata"].get("document_id")
        return any(link["document_type"] == TYPES[target] and link["document_id"] == identity for link in links)

    def field(self, name, section, key):
        return self.docs.get(name, {}).get(section, {}).get(key, {})


def risk_details(row, legacy=False):
    return {k: row.get(k) for k in ("id", "risk_description", "significance", "owner_accepted",
                                      "potential_response")} | {
        "owner_acceptance_scope": ("Unstructured in v0.2.0; consult the original sources."
                                   if legacy else row.get("owner_acceptance_scope"))}


def record_lookup(pkg, rid):
    name, path, row = pkg.index[rid]
    result = {"document": name, "path": path, "record": row}
    if rid.startswith("OPA-RSK-"):
        result["record"] = {**row, **risk_details(row, pkg.docs[name]["metadata"]["schema_version"] == "0.2.0")}
    # Follow behavior -> feature -> capability to expose the intended benefit.
    related = {}
    unavailable = set()
    pending = [ref for _, ref in refs(row)]
    while pending:
        ref = pending.pop(0)
        if ref in related or ref == rid:
            continue
        if ref not in pkg.index:
            unavailable.add(ref)
            continue
        target_name, _, target = pkg.index[ref]
        if not pkg.linked(name, target_name):
            unavailable.add(ref)
            continue
        related[ref] = target
        if ref.startswith("PV-FTR-"):
            pending.extend(val(target, "capability_refs", []))
    result["related_records"] = related
    if unavailable:
        result["unresolved_references"] = sorted(unavailable)
    interests = {rid, *related}
    result["referenced_by"] = [i for i, (_, _, r) in pkg.index.items()
                               if i not in interests and pkg.linked(pkg.index[i][0], name) and any(t in interests for _, t in refs(r))]
    context = {}
    for n, section, key in [
        ("opportunity", "preliminary_resources_and_feasibility", "constraints"),
        ("opportunity", "risks_assumptions_and_unknowns", "unresolved_questions"),
        ("mvp_scope", "scope_review_and_owner_approval", "approval_conditions"),
    ]:
        if n in pkg.docs and (pkg.linked(name, n) or pkg.linked(n, name)):
            field = pkg.field(n, section, key)
            if field.get("value"):
                context[f"{n}.{section}.{key}"] = field
    result["product_context"] = context
    return result


def semantics(pkg, note):
    doc_ids = {d["metadata"]["document_id"]: n for n, d in pkg.docs.items()}
    owner_decisions = decisions(pkg)
    if len(doc_ids) != len(pkg.docs):
        note("error", "document_id must identify exactly one document")
    for rid in pkg.duplicates:
        note("error", f"duplicate record ID {rid}")
    for name, doc in pkg.docs.items():
        meta = doc["metadata"]
        proposals = [path.removeprefix(name + ".") for path, item in owner_decisions.items()
                     if item["document"] == name and item["field"]["status"] == "proposed"]
        if meta["lifecycle_status"] == "completed" and proposals:
            note("warning", f"{name}: completed with Owner proposals not yet put to the Owner: {', '.join(proposals)}")
        if instant(meta["updated_at"]) < instant(meta["created_at"]):
            note("error", f"{name}: updated_at precedes created_at")
        known_types = set()
        for link in meta.get("related_documents", []):
            typ, identity = link["document_type"], link["document_id"]
            if typ in known_types:
                note("error", f"{name}: ambiguous related document type {typ}")
            known_types.add(typ)
            target = next((n for n, t in TYPES.items() if t == typ), None)
            if target not in pkg.docs and identity not in doc_ids:
                note("unavailable", f"{name}: related document {identity} ({typ}) not supplied")
            elif target == name or doc_ids.get(identity) != target or target is None:
                note("error", f"{name}: incorrect related document {identity} ({typ})")
            else:
                target_meta = pkg.docs[target]["metadata"]
                for key in ("organization_ref", "product_ref"):
                    if meta.get(key) and target_meta.get(key) and meta[key] != target_meta[key]:
                        note("error", f"{name} and {target}: different {key}")
        for path, target in refs(doc):
            prefix = target.split("-")[0]
            expected = {"OPA": "opportunity", "PV": "product_vision", "MS": "mvp_scope", "VC": "validation_criteria"}[prefix]
            if expected not in pkg.docs:
                note("unavailable", f"{name}.{path}: {expected} needed to resolve {target}")
            elif target not in pkg.index or not pkg.linked(name, expected) or pkg.index[target][0] != expected:
                note("error", f"{name}.{path}: {target} absent from the specifically related document")
        if meta["schema_version"] == "0.3.0":
            for path, field in walk(doc):
                if isinstance(field, dict) and field.get("status") == CONFIRMED:
                    if not any(s["type"] in OWNER for s in field["source"]):
                        note("error", f"{name}.{path}: confirmed choice requires an attributable Owner source")

    blocked = set()
    for row in pkg.records("product_vision", "PV-COV"):
        ref, typ = val(row, "area_ref"), val(row, "area_type")
        if ref and typ == "section" and (ref == "metadata" or ref not in schema("0.3.0", "product_vision", None).schema["properties"]):
            note("error", f"{row['id']}: unknown Vision section {ref}")
        if ref and typ in AREA and (not ref.startswith("PV-" + AREA[typ] + "-") or ref not in pkg.index):
            note("error", f"{row['id']}: invalid {typ} reference {ref}")
        disposition = row["vision_disposition"]
        if disposition["status"] == CONFIRMED and disposition["value"] in (
                "intentionally_deferred", "explicitly_excluded", "determined_unnecessary"):
            blocked.add(ref)

    selected, capabilities = set(), set()
    for row in pkg.records("mvp_scope", "MS-SCP"):
        feature = val(row, "source_feature_ref")
        if feature in selected:
            note("error", f"{row['id']}: duplicate source_feature_ref {feature}")
        selected.add(feature)
        if val(row, "disposition") == "included" and feature in pkg.index:
            caps = val(pkg.index[feature][2], "capability_refs", [])
            capabilities.update(caps)
            conflicts = blocked.intersection([feature, *caps])
            if conflicts:
                note("warning", f"{row['id']}: resolve included feature versus Vision disposition {sorted(conflicts)}")
    for row in pkg.records("product_vision", "PV-REL"):
        source, target = val(row, "source_capability_ref"), val(row, "target_capability_ref")
        if val(row, "relationship_type") == "depends_on" and source in capabilities and target not in capabilities:
            note("warning", f"{row['id']}: {source} depends on {target} without an included feature")
    if "validation_criteria" in pkg.docs and pkg.linked("validation_criteria", "opportunity"):
        covered = {r for row in pkg.records("validation_criteria", "VC-CRT") for r in val(row, "related_record_refs", [])}
        for row in pkg.records("opportunity", "OPA-ASM"):
            if val(row, "importance") == "high" and val(row, "validation_needed") is True and row["id"] not in covered:
                note("warning", f"{row['id']}: high importance, validation_needed=true, absent from criterion references")


def revision(pkg, name):
    meta = pkg.docs[name]["metadata"]
    return f"{meta['document_id']} @ {meta['updated_at']} [{pkg.hashes[name][:12]}]"


def connected(before, after, name):
    a, b = before.docs[name]["metadata"], after.docs[name]["metadata"]
    return (a["document_id"] == b["document_id"] or a["document_id"] in b["supersedes"]
            or a["superseded_by"] == b["document_id"])


def history_checks(chain, note):
    docs_seen = {}
    for pkg in chain:
        for name, doc in pkg.docs.items():
            meta = doc["metadata"]
            docs_seen[meta["document_id"]] = name
    for name, doc in chain[-1].docs.items():
        meta = doc["metadata"]
        for ref in [*meta["supersedes"], meta["superseded_by"]]:
            if ref and ref not in docs_seen:
                note("unavailable", f"{name}: supersession document {ref} not supplied")
            elif ref and (ref == meta["document_id"] or docs_seen[ref] != name):
                note("error", f"{name}: invalid supersession reference {ref}")
    if len(chain) == 1:
        note("unavailable", "no earlier revision supplied; identifier stability and historical criteria unverified")
        return
    retired = set()
    first_outcome = {}
    for step, pkg in enumerate(chain):
        before = chain[step - 1] if step else None
        for name in pkg.docs:
            if before and name not in before.docs:
                note("unavailable", f"{name}: missing from previous snapshot")
            if before and name in before.docs:
                for key in ("organization_ref", "product_ref"):
                    old_context = before.docs[name]["metadata"].get(key)
                    new_context = pkg.docs[name]["metadata"].get(key)
                    if old_context and new_context and old_context != new_context:
                        note("error", f"{name}: different {key} across revisions")
                if not connected(before, pkg, name):
                    note("error", f"{name}: unrelated revision identities in --against sequence")
                    continue
                if instant(pkg.docs[name]["metadata"]["updated_at"]) < instant(before.docs[name]["metadata"]["updated_at"]):
                    note("error", f"{name}: revisions are out of order")
                old = {i for i, (n, _, _) in before.index.items() if n == name}
                new = {i for i, (n, _, _) in pkg.index.items() if n == name}
                for rid in sorted(old - new):
                    retired.add(rid)
                    note("warning", f"{rid}: record retired or split; retain prior meaning and review affected references")
                for rid in sorted((new - old) & retired):
                    note("warning", f"{rid}: retired identifier reappeared; check identity and original meaning")
                for rid in sorted(old & new):
                    if rid.startswith("MS-SCP-") and val(before.index[rid][2], "source_feature_ref") != val(pkg.index[rid][2], "source_feature_ref"):
                        note("error", f"{rid}: stable scope decision retargeted to a different feature")
        for row in pkg.records("validation_criteria", "VC-CRT"):
            rid = row["id"]
            previous = before.index.get(rid) if before else None
            recorded = rid in first_outcome
            if val(row, "outcome") is not None and not recorded:
                first_outcome[rid] = revision(pkg, "validation_criteria")
                if not previous:
                    note("unavailable", f"{rid}: earlier success criteria before the first supplied outcome unavailable")
            if rid in first_outcome and previous:
                old, new = val(previous[2], "success_criteria"), val(row, "success_criteria")
                if old != new:
                    note("warning", f"{rid}: success criteria changed from {old!r} to {new!r}; previous "
                         f"{revision(before, 'validation_criteria')}, current {revision(pkg, 'validation_criteria')}, "
                         f"first outcome {first_outcome[rid]}, earlier outcome recorded={recorded}")
        if not before:
            continue
        approval = before.field("mvp_scope", "scope_review_and_owner_approval", "scope_decision")
        if approval.get("value") in ("approved", "approved_with_conditions") and "mvp_scope" in pkg.docs:
            changed = []
            for key in ("mvp_scope_selection", "mvp_completion_criteria", "scope_rationale_and_coherence",
                        "mvp_objectives", "mvp_identity_and_context", "scope_review_and_owner_approval"):
                if before.docs["mvp_scope"].get(key) != pkg.docs["mvp_scope"].get(key):
                    changed.append(key)
            affected = set()
            for row in before.records("mvp_scope", "MS-SCP"):
                if val(row, "disposition") == "included":
                    feature = val(row, "source_feature_ref")
                    affected.add(feature)
                    if feature in before.index:
                        affected.update(val(before.index[feature][2], "capability_refs", []))
            for snap in (before, pkg):
                for rid, (n, _, row) in snap.index.items():
                    if n == "product_vision" and any(t in affected for _, t in refs(row)):
                        if before.index.get(rid, (None, None, None))[2] != pkg.index.get(rid, (None, None, None))[2]:
                            changed.append(rid)
            for rid in sorted(affected):
                if before.index.get(rid, (None, None, None))[2] != pkg.index.get(rid, (None, None, None))[2]:
                    changed.append(rid)
            if before.field("opportunity","preliminary_resources_and_feasibility","constraints") != pkg.field("opportunity","preliminary_resources_and_feasibility","constraints"):
                changed.append("opportunity constraints")
            if changed:
                note("warning", f"reconsider approved scope against changed {', '.join(dict.fromkeys(changed))}; judge materiality")
        for row in pkg.records("validation_criteria", "VC-CRT"):
            impacted = [t for _, t in refs(row) if t in before.index and t in pkg.index and before.index[t][2] != pkg.index[t][2]]
            if impacted:
                note("warning", f"{row['id']}: reconsider criterion against changed {', '.join(impacted)}; preserve earlier evaluations")


# The field catalogue includes decisions without record IDs and item-level decisions.
RESERVED = {
    "opportunity": {
        "owner_objectives": "primary_objective objective_categories desired_outcomes owner_priorities owner_success_definition",
        "intended_audience.audience_groups[]": "priority",
        "opportunity_rationale": "expected_value_to_audience",
        "sustainability_and_adoption": "sustainability_approach",
        "risks_assumptions_and_unknowns.risks[]": "owner_accepted",
        "assessment_and_recommendation": "owner_decision",
    },
    "product_vision": {
        "product_identity_and_positioning": "product_name product_category positioning_statement",
        "product_vision": "vision_statement intended_future_state long_term_aspirations product_ambition",
        "value_proposition_and_benefits": "primary_value_proposition",
        "product_principles_and_experience_philosophy": "experience_philosophy",
        "product_principles_and_experience_philosophy.principles[]": "statement",
        "press_release_and_faq": "press_release_applicability",
        "discovery_coverage_and_detail": "discovery_pace_preference",
        "discovery_coverage_and_detail.discovery_coverage[]": "vision_disposition",
    },
    "mvp_scope": {
        "mvp_identity_and_context": "mvp_name release_intent",
        "mvp_objectives": "primary_objective supporting_objectives",
        "mvp_scope_selection.scope_decisions[]": "disposition",
        "scope_review_and_owner_approval": "scope_decision decision_rationale approval_conditions",
    },
    "validation_criteria": {
        "validation_objectives": "primary_objective supporting_objectives",
        "validation_criteria.criteria[]": "success_criteria",
        "evaluation_and_next_steps": "owner_decision decision_rationale",
    },
}


def decisions(pkg):
    items = {}
    for name, doc in pkg.docs.items():
        for group, keys in RESERVED[name].items():
            section = group.removesuffix("[]")
            try:
                parent = at(doc, section)
            except KeyError:
                parent = {}
            rows = parent.get("value", []) if group.endswith("[]") else [parent]
            for row in rows:
                for key in keys.split():
                    path = f"{row.get('id', name + '.' + section)}.{key}"
                    field = row.get(key, {"value": None, "status": "unresolved", "source": []})
                    detail = {"document": name, "field": field}
                    if key == "owner_accepted":
                        detail["risk"] = risk_details(row, doc["metadata"]["schema_version"] == "0.2.0")
                    items[path] = detail
    return items


def review(pkg, previous=None, expand=False):
    old = decisions(previous) if previous else {}
    result = {k: {} for k in ("due", "changed", "open", "confirmed")}
    current = decisions(pkg)
    for path, item in current.items():
        name, field = item["document"], item["field"]
        stage = pkg.docs[name]["metadata"]["lifecycle_status"]
        if previous and item != old.get(path):
            result["changed"][path] = item
        left_open = ("risk" in item and field["status"] == "unresolved" and
                     any(s["type"] == "owner_conversation" and (s.get("reference") or "").strip() for s in field["source"]))
        if field["status"] == CONFIRMED:
            group = "confirmed"
        elif left_open:
            group = "open"
        elif (path.startswith("validation_criteria.evaluation_and_next_steps.") and
              not pkg.field(name, "evaluation_and_next_steps", "cpo_recommendation").get("value")
              and not any(val(r, "outcome") is not None for r in pkg.records(name, "VC-CRT"))):
            group = "open"
        elif ("risk" in item or field["status"] == "proposed" or stage == "ready_for_owner_review"
              or path.endswith((".primary_objective", ".scope_decision", ".success_criteria", ".owner_decision"))):
            group = "due"
        else:
            group = "open"
        if group == "open" and not expand:
            result[group][path] = ("Left open by Owner" if left_open else
                                   "Awaiting evaluation" if path.startswith("validation_criteria.evaluation_and_next_steps.")
                                   else "Not yet decided.")
        else:
            result[group][path] = item
    if previous:
        for path in old.keys() - current.keys():
            result["changed"][path] = {"previous": old[path], "current": "absent from supplied snapshot"}
    if not expand:
        confirmed = result["confirmed"]
        result["confirmed"] = {"counts": dict(Counter(i["document"] for i in confirmed.values())),
                               "risks": {k: i["risk"] for k, i in confirmed.items() if "risk" in i}}
    if previous:
        messages = []
        history_checks([previous, pkg], lambda level, msg: messages.append(msg) if level == "warning" else None)
        result["changed"]["upstream_review"] = messages
    else:
        result["history"] = "Earlier review unavailable."
    return result


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(", ", ": "))


def operational(pkg, name):
    doc = pkg.docs[name]
    template = (METHOD / name / "template.md").read_text(encoding="utf-8")
    lines = [f"# {TYPES[name].replace('_', ' ').title()}", "", f"Generated from {name}.json."]
    order = re.findall(r"<!-- Field: ([\w.\[\]]+) -->", template)
    ranks = {p: i for i, p in enumerate(order)}

    def emit(data, path, pattern):
        if isinstance(data, dict) and {"value", "source", "status"} <= data.keys():
            value = data["value"]
            if isinstance(value, list) and any(isinstance(x, dict) and "id" in x for x in value):
                lines.extend(["", f"**{path}**", f"Standing: {data['status']}; sources: {compact(data['source'])}"])
                for row in value:
                    emit(row, f"{path}[{row['id']}]", pattern + "[]")
            else:
                lines.extend(["", f"**{path}**", compact(data)])
        elif isinstance(data, dict):
            if str(data.get("id", "")).startswith("OPA-RSK-") and "owner_acceptance_scope" not in data:
                legacy = doc["metadata"]["schema_version"] == "0.2.0"
                data = {**data, "owner_acceptance_scope": "Unstructured in v0.2.0" if legacy else "Open"}
            for k in sorted(data, key=lambda key: ranks.get(f"{pattern}.{key}", len(ranks))):
                emit(data[k], f"{path}.{k}", f"{pattern}.{k}")
        else:
            lines.extend(["", f"**{path}**", compact(data)])

    for section in sorted(doc, key=lambda k: next((i for i, p in enumerate(order) if p.startswith(k + ".")), len(order))):
        lines.extend(["", "## " + section.replace("_", " ").title()])
        emit(doc[section], section, section)
    return "\n".join(lines) + "\n"


PRIOR_LAYOUTS = ("people_v1", "conditional_conditions", "named_scope", "id_only_scope")


def previous_block(pkg, name, kind, additional, layout):
    if kind == "revision":
        links = pkg.docs[name]["metadata"].get("related_documents", [])
        needed = {name, *additional, *(n for n, typ in TYPES.items() if any(l["document_type"] == typ for l in links))}
        if needed - pkg.docs.keys():
            raise ValueError(f"{name}: missing cited revisions {sorted(needed - pkg.docs.keys())}")
        return "\n".join(f"- [{n}.json]({n}.json) · {revision(pkg, n)} <!-- sha256:{pkg.hashes[n]} -->"
                         for n in TYPES if n in needed)
    if additional:
        raise ValueError("extra sources belong on the revision marker")
    sources = []

    def describe(field, words=None):
        value = field.get("value")
        if value is None:
            label = "Open"
        elif words:
            label = words[value]
        elif isinstance(value, list):
            label = ", ".join(map(str, value)) or "None recorded"
        else:
            label = str(value).replace("_", " ")
        status = field.get("status", "unresolved")
        standing = {CONFIRMED: "confirmed by Owner", "owner_stated": "stated by Owner",
                    "assessed": "CPO assessment"}.get(status, status)
        cites = []
        for source in field.get("source", []):
            if source not in sources:
                sources.append(source)
            cites.append(str(sources.index(source) + 1))
        return f"{label} ({standing})" + (" [" + ", ".join(cites) + "]" if cites else "")

    if kind == "scope" and name == "mvp_scope":
        rows = pkg.records(name, "MS-SCP")
        feature_names = {} if layout == "id_only_scope" else {r["id"]: val(r, "name") for r in pkg.records("product_vision", "PV-FTR")}
        lines = []
        for row in rows:
            reference = val(row, "source_feature_ref")
            feature_name = feature_names.get(reference)
            feature = f"{feature_name} ({reference})" if feature_name else reference
            lines.append(f"- {row['id']} · {feature} · {describe(row['disposition'])}")
        if not lines:
            lines.append("No features shortlisted.")
    elif kind == "decisions":
        focus = {"opportunity": ("assessment_and_recommendation", "owner_decision", "Investment decision"),
                 "product_vision": ("product_vision", "vision_statement", "Product direction"),
                 "mvp_scope": ("scope_review_and_owner_approval", "scope_decision", "Scope decision"),
                 "validation_criteria": ("evaluation_and_next_steps", "owner_decision", "Next decision")}
        section, field, label = focus[name]
        lines = [f"- {label} · {describe(pkg.field(name, section, field))}"]
        if name == "mvp_scope" and (layout != "conditional_conditions" or pkg.field(name, section, field).get("value") == "approved_with_conditions"):
            lines.append("- Approval conditions · " + describe(pkg.field(name, section, "approval_conditions")))
        for row in pkg.records(name, "OPA-RSK"):
            exposure = describe(row["risk_description"])
            decision = describe(row["owner_accepted"], {True: "Accepted", False: "Declined"})
            scope = row.get("owner_acceptance_scope")
            legacy = pkg.docs[name]["metadata"]["schema_version"] == "0.2.0"
            scope_text = describe(scope) if scope else ("Unstructured in v0.2.0" if legacy else "Open")
            lines.extend([f"- {row['id']} · {exposure}", f"  - {decision} · Scope · {scope_text}",
                          f"  - Response · {describe(row['potential_response'])}"])
    else:
        raise ValueError(f"unsupported block {kind} for {name}")
    if sources:
        lines.append("")
        for i, source in enumerate(sources, 1):
            parts = [source.get(k) for k in ("title", "reference", "description", "accessed_at") if source.get(k)]
            lines.append(f"[{i}] " + " · ".join(dict.fromkeys(parts)))
    return "\n".join(lines)


def source_text(source):
    if source["type"] in ("runtime_analysis", "runtime_derivation"):
        return "CPO analysis"
    reference = source.get("reference") or ""
    label = source.get("title") or reference or source.get("description") or source["type"].replace("_", " ")
    label = label.replace("[", "\\[").replace("]", "\\]").replace("\n", " ")
    if re.match(r"https?://|[^\s]+\.(?:jsonl|json|md|pdf)(?:#|$)", reference):
        locator = quote(reference.replace("\\", "/"), safe="/:#?=&%+@,;~")
        return f"[{label}]({locator})"
    return label


def block(pkg, name, kind, additional=(), *, layout="people"):
    if layout in PRIOR_LAYOUTS and layout != "people_v1":
        return previous_block(pkg, name, kind, additional, layout)
    if layout not in ("people", "people_v1"):
        raise ValueError(f"unknown publication layout {layout}")
    if kind == "revision":
        links = pkg.docs[name]["metadata"].get("related_documents", [])
        needed = {name, *additional, *(n for n, typ in TYPES.items() if any(l["document_type"] == typ for l in links))}
        if needed - pkg.docs.keys():
            raise ValueError(f"{name}: missing cited revisions {sorted(needed - pkg.docs.keys())}")
        labels = {"opportunity": "Opportunity", "product_vision": "Product Vision", "mvp_scope": "MVP Scope",
                  "validation_criteria": "Validation Plan"}
        ordered = [n for n in TYPES if n in needed]
        visible = "Based on: " + " · ".join(f"{labels[n]} (updated {pkg.docs[n]['metadata']['updated_at'][:10]})" for n in ordered)
        comments = [f"<!-- {n}.json · {pkg.docs[n]['metadata']['document_id']} · {pkg.docs[n]['metadata']['updated_at']} · sha256:{pkg.hashes[n]} -->"
                    for n in ordered]
        return "\n".join([visible, *comments])
    if additional:
        raise ValueError("extra sources belong on the revision marker")
    trace = {}

    def describe(path, field, words=None):
        trace[path] = field
        value, status = field.get("value"), field.get("status", "unresolved")
        if value is None or (value == [] and status == "unresolved"):
            return "Not yet decided"
        if words:
            label = words[value]
        elif isinstance(value, list):
            label = ", ".join(map(str, value)) or "None recorded"
        else:
            label = str(value)
            if layout == "people_v1":
                label = label.replace("_", " ")
            elif path.endswith((".owner_decision", ".scope_decision", ".disposition")):
                label = label.replace("_", " ")
                label = label[:1].upper() + label[1:]
        standing = {CONFIRMED: "confirmed by Owner", "owner_stated": "stated by Owner",
                    "assessed": "CPO assessment", "proposed": "proposed for Owner"}.get(status)
        return label + (f" ({standing})" if standing else "")

    if kind == "scope" and name == "mvp_scope":
        lines = []
        for row in pkg.records(name, "MS-SCP"):
            reference = val(row, "source_feature_ref")
            feature = pkg.index.get(reference)
            feature_name = val(feature[2], "name") if feature and feature[0] == "product_vision" else None
            trace[row['id'] + '.source_feature_ref'] = row['source_feature_ref']
            if feature_name:
                trace[reference + '.name'] = feature[2]['name']
            lines.append(f"- {feature_name or 'Feature name not supplied'} · {describe(row['id'] + '.disposition', row['disposition'])}")
        if not lines:
            lines.append("No features shortlisted.")
    elif kind == "decisions":
        focus = {"opportunity": ("assessment_and_recommendation", "owner_decision", "Investment decision"),
                 "product_vision": ("product_vision", "vision_statement", "Product direction"),
                 "mvp_scope": ("scope_review_and_owner_approval", "scope_decision", "Scope decision"),
                 "validation_criteria": ("evaluation_and_next_steps", "owner_decision", "Next decision")}
        section, field, label = focus[name]
        decision = pkg.field(name, section, field)
        lines = [f"- {label} · {describe(name + '.' + section + '.' + field, decision)}"]
        if name == "mvp_scope":
            conditions = pkg.field(name, section, "approval_conditions")
            path = name + '.' + section + '.approval_conditions'
            trace[path] = conditions
            if decision.get("value") == "approved_with_conditions":
                lines.append("- Approval conditions · " + describe(path, conditions))
        for row in pkg.records(name, "OPA-RSK"):
            rid = row['id']
            exposure = describe(rid + '.risk_description', row['risk_description'])
            owner = describe(rid + '.owner_accepted', row['owner_accepted'], {True: "Accepted", False: "Declined"})
            scope = (describe(rid + '.owner_acceptance_scope', row['owner_acceptance_scope']) if 'owner_acceptance_scope' in row
                     else 'Unstructured in v0.2.0' if pkg.docs[name]['metadata']['schema_version'] == '0.2.0' else 'Not yet decided')
            response = describe(rid + '.potential_response', row['potential_response'])
            lines.extend([f"- {exposure}", f"  - Owner decision · {owner} · Scope · {scope}", f"  - Response · {response}"])
    else:
        raise ValueError(f"unsupported block {kind} for {name}")
    lines.extend(['', '<details><summary>Records and sources</summary>', ''])
    for path, field in trace.items():
        sources = list(dict.fromkeys(source_text(s) for s in field.get('source', [])))
        reference = f" → `{field.get('value')}`" if path.endswith('.source_feature_ref') else ''
        lines.append(f"- `{path}`{reference}" + (" · " + "; ".join(sources) if sources else ""))
    digest = hashlib.sha256(json.dumps(trace, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    lines.extend(['', f'<!-- records-sha256:{digest} -->', '</details>'])
    return '\n'.join(lines)


TOKEN = re.compile(r"^<!-- (pd:(\w+)((?: [a-z_]+)*)|/pd) -->(?=\r?$)", re.M)


def publication(pkg, name, source, refresh=False):
    pieces, counts, open_block, last = [], Counter(), None, 0
    required = {"revision", "decisions"} | ({"scope"} if name == "mvp_scope" else set())
    for m in TOKEN.finditer(source):
        if m[2]:
            if open_block or m[2] not in required or counts[m[2]]:
                raise ValueError(f"{name}: duplicate, nested or unknown publication block {m[2]}")
            open_block = m[2]
            additional = m[3].split()
            pieces.append(source[last:m.end()])
            last = m.end()
        else:
            if open_block is None:
                raise ValueError(f"{name}: unexpected /pd")
            expected = "\n" + block(pkg, name, open_block, additional) + "\n"
            accepted = [expected, *("\n" + block(pkg, name, open_block, additional, layout=layout) + "\n"
                                    for layout in PRIOR_LAYOUTS)]
            if source[last:].startswith("\r\n"):
                expected = expected.replace("\n", "\r\n")
                accepted = [text.replace("\n", "\r\n") for text in accepted]
            actual = source[last:m.start()]
            if not refresh and actual not in accepted:
                raise ValueError(f"{name}: stale {open_block} block; reconcile the publication with its sources")
            pieces.extend([expected if refresh else actual, m[0]])
            counts[open_block] += 1
            open_block, last = None, m.end()
    if open_block or required.difference(counts):
        raise ValueError(f"{name}: missing or unclosed publication blocks {sorted(required.difference(counts))}")
    pieces.append(source[last:])
    if len(re.findall(r"<!--\s*(?:pd:|/pd\b)", source)) != 2 * sum(counts.values()):
        raise ValueError(f"{name}: malformed publication marker")
    if not refresh:
        prose = re.sub(r"^<!-- pd:\w+(?: [a-z_]+)* -->\r?$.*?^<!-- /pd -->\r?$", "", source,
                       flags=re.M | re.S)
        paragraphs = [line.strip() for line in prose.splitlines() if line.strip() and not line.startswith("#")]
        if not paragraphs or any("Replace this guidance and title" in line for line in paragraphs):
            raise ValueError(f"{name}: publication needs authored prose for its reader")
    return "".join(pieces)


def check_shape(pkg, args, note):
    ok = True
    for name, doc in pkg.docs.items():
        try:
            validator = schema(doc["metadata"].get("schema_version"), name, args.schema_dir)
            for err in validator.iter_errors(doc):
                path = ".".join(map(str, err.absolute_path))
                note("error", f"{name}.{path}: {err.message}")
                ok = False
        except MissingHistory as exc:
            note("unavailable", str(exc))
            ok = False
    return ok


def check_legacy_fields(pkg, name, source, note):
    """Check scalar envelopes at their locations in the marker-based historical view."""
    markers = list(re.finditer(r"<!-- Field: ([\w.\[\]]+) -->", source))
    sections = {m[1]: source[m.end():markers[i+1].start() if i+1 < len(markers) else len(source)]
                for i, m in enumerate(markers)}
    for path, field in walk(pkg.docs[name]):
        if not isinstance(field, dict) or not {"value", "status", "source"} <= field.keys():
            continue
        value = field["value"]
        if isinstance(value, (dict, list)) and (isinstance(value, dict) or any(isinstance(x, dict) for x in value)):
            continue
        marker = re.sub(r"\.(\d+)(?=\.|$)", r"[\1]", path)
        body = sections.get(marker, "").lstrip()
        if value is None:
            expected = "Unresolved / absent value (`null`)."
        elif isinstance(value, list):
            expected = "\n".join("- " + str(x) for x in value) or "No items recorded (empty array)."
        elif isinstance(value, bool):
            expected = str(value).lower()
        else:
            expected = str(value)
        standing = f"**Status:** `{field['status']}`"
        if not body.startswith(expected + "\n\n" + standing):
            note("error", f"{name}.{path}: legacy field differs at its own marker")
    note("unavailable", f"{name}.md: historical scalar values and standing checked; full legacy presentation needs review")


def validate(pkg, prior, args):
    findings = []
    def note(level, msg):
        findings.append((level, msg))

    if not args.partial:
        for name in TYPES.keys() - pkg.docs.keys():
            note("error", f"missing {name}.json")
    valid = True
    for snapshot in [*prior, pkg]:
        if check_shape(snapshot, args, note):
            semantics(snapshot, note)
        else:
            valid = False
    if valid:
        history_checks([*prior, pkg], note)
        for name, doc in pkg.docs.items():
            if args.records_only:
                continue
            pub = pkg.folder / f"{name}.publication.md"
            view = pkg.folder / f"{name}.md"
            legacy = doc["metadata"]["schema_version"] == "0.2.0"
            if pub.exists():
                source = pub.read_text(encoding="utf-8-sig")
                if legacy and "<!-- pd:" not in source:
                    cited = re.findall(r"\[([a-z_]+)\.json\].*?SHA-256 ([a-fA-F0-9]{64})", source)
                    for n, digest in cited:
                        if pkg.hashes.get(n) != digest:
                            note("error", f"{name}: stale legacy attribution for {n}")
                    note("unavailable", f"{name}: historical publication prose needs editorial review")
                else:
                    try:
                        publication(pkg, name, source)
                    except ValueError as exc:
                        note("error", str(exc))
            elif not args.partial or doc["metadata"]["lifecycle_status"] == "completed":
                note("error", f"missing {pub.name}")
            if view.exists():
                source = view.read_text(encoding="utf-8-sig")
                if source != operational(pkg, name):
                    if legacy and "<!-- Field:" in source:
                        check_legacy_fields(pkg, name, source, note)
                    else:
                        note("error", f"{view.name}: operational field values, standing or position differ from canonical render")
    for level, message in dict.fromkeys(findings):
        print(f"{level.upper()}  {message}")
    errors = sum(level == "error" for level, _ in findings)
    print(f"{len(pkg.docs)} current documents; {errors} errors.")
    return 1 if errors else (2 if not valid else 0)


def select(pkg, selector):
    head, _, rest = selector.partition(".")
    if head in pkg.index:
        name, _, row = pkg.index[head]
        if not rest:
            return record_lookup(pkg, head)
        if head.startswith("OPA-RSK-") and rest.split(".")[0] in ("owner_accepted", "owner_acceptance_scope"):
            return risk_details(row, pkg.docs[name]["metadata"]["schema_version"] == "0.2.0")
        data = row
    elif head in pkg.docs and rest:
        name, data = head, pkg.docs[head]
    else:
        raise ValueError(f"unknown record or field {selector!r}")
    parts = rest.split(".")
    for i, part in enumerate(parts):
        if isinstance(data, dict) and str(data.get("id", "")).startswith("OPA-RSK-") and part in ("owner_accepted", "owner_acceptance_scope"):
            return risk_details(data, pkg.docs[name]["metadata"]["schema_version"] == "0.2.0")
        if isinstance(data, dict) and {"value", "source", "status"} <= data.keys() and part in ("value", "status", "source") and (i == len(parts) - 1 or not isinstance(data["value"], list)):
            return data
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    check = subs.add_parser("validate", help="verify canonical documents and supplied views")
    check.add_argument("--partial", action="store_true", help="allow missing documents during discovery")
    check.add_argument("--records-only", action="store_true", help="verify canonical JSON only")
    show = subs.add_parser("show", help="retrieve a sourced record, field or decision review")
    show.add_argument("selector", nargs="?", help="stable ID, ID.field or document.section.field")
    show.add_argument("--decisions", action="store_true")
    show.add_argument("--expand", action="store_true", help="expand confirmed decisions")
    render = subs.add_parser("render", help="render an operational view or publication blocks")
    render.add_argument("document", choices=TYPES)
    choice = render.add_mutually_exclusive_group()
    choice.add_argument("--block", choices=("scope", "decisions", "revision"))
    choice.add_argument("--publication", type=Path, help="reconcile blocks in this authored publication")
    render.add_argument("--output", type=Path, help="write UTF-8 output (stdout by default)")
    for sub in (check, show, render):
        sub.add_argument("--dir", type=Path, default=Path.cwd(), help="directory containing canonical JSON")
    for sub in (check, show):
        sub.add_argument("--against", type=Path, action="append", default=[], help="previous snapshot; repeat oldest first")
    check.add_argument("--schema-dir", type=Path, help="override the bundled v0.2.0 schemas with a matching pinned export")
    args = parser.parse_args(argv)
    try:
        pkg = Package(args.dir)
        prior = [Package(p) for p in getattr(args, "against", [])]
        if args.command == "validate":
            return validate(pkg, prior, args)
        if pkg.duplicates:
            raise ValueError(f"ambiguous record IDs: {sorted(set(pkg.duplicates))}")
        if args.command == "show":
            if bool(args.decisions) == bool(args.selector):
                parser.error("choose one selector or --decisions")
            if args.decisions:
                result = review(pkg, prior[-1] if prior else None, args.expand)
                if len(prior) > 1:
                    findings = []
                    history_checks([*prior, pkg], lambda level, msg: findings.append(f"{level}: {msg}"))
                    result["changed"]["upstream_review"] = findings
            else:
                result = select(pkg, args.selector)
            print(json.dumps(result, indent=2, ensure_ascii=False))
            return 0
        name = args.document
        if name not in pkg.docs:
            raise ValueError(f"{name}.json not supplied")
        if args.publication:
            source = args.publication.read_bytes().decode("utf-8")
            output = publication(pkg, name, source, refresh=True)
        elif args.block:
            output = block(pkg, name, args.block) + "\n"
        else:
            output = operational(pkg, name)
        if args.output:
            if args.output.suffix.lower() != ".md":
                raise ValueError("render output must be a Markdown file")
            if args.output.exists() and not (args.publication and args.output.resolve() == args.publication.resolve()) and args.output.resolve() != (pkg.folder / f"{name}.md").resolve():
                raise ValueError("existing output must be the named operational view or supplied authored publication")
            args.output.write_text(output, encoding="utf-8", newline="\n")
        else:
            sys.stdout.write(output)
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print(f"ERROR  {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
