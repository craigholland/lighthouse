# Product Definition tools

Run these commands from this directory with Python 3.15 and the dependencies in [requirements.txt](requirements.txt). Use a virtual environment outside the engagement. The CLI uses local files, including the schemas bundled with this directory. It runs independently of the desktop app and Backend.

```sh
python -m pip install -r requirements.txt
python pd.py validate --dir tests/fixtures
python pd.py show PV-BHV-001 --dir tests/fixtures
python pd.py show OPA-RSK-001.owner_accepted --dir tests/fixtures
python pd.py show opportunity.problem_and_opportunity.current_context --dir tests/fixtures
python pd.py show --decisions --dir tests/fixtures
python -m unittest discover -s tests -v
```

## Validate an engagement

`validate --dir PACKAGE` checks the four canonical JSON documents, required publications and any supplied operational views. Draft 2020-12 validation uses local registered URNs and checks timestamp formats. Semantic checks resolve stable and typed references in the named related documents, highlight coverage or dependency conflicts and enforce scoped risk decisions. The document's own lifecycle determines its schema requirements. A successful check on a draft preserves its draft status.

Use `--records-only` during authoring to check just JSON. Add `--partial` while gathering an incomplete set. Missing upstream evidence is identified explicitly. A completed document still needs its publication when checking views. Supply `--against SNAPSHOT` for revision checks. Repeat oldest first. Keep immutable snapshots of all four documents if you need continuity across an outcome reset or a feature split.

Errors indicate a broken contract, identity, reference or rendered value. Warnings identify matters for a CPO to reconsider, including uncovered high-importance assumptions, missing dependency coverage, affected approvals, changed success criteria at or after a first observed outcome and a completed document that still holds Owner proposals. Unavailable evidence identifies a limit on what the checks establish. Exit 0 means the requested checks ran without errors, including review warnings. Exit 1 means an input or check failed. Exit 2 means required historical schemas were unavailable. A source digest verifies the named bytes. It cannot establish the truth of the source or the fidelity of authored prose.

## Retrieve a decision or a definition

Use `show ID` for the record, relevant references and Product context, or `show document.section.field` for one field. Paths can address a record through its stable ID or its literal JSON position, for example `opportunity.risks_assumptions_and_unknowns.risks.value.0.owner_accepted`. Either risk-decision route returns the value, scope, standing, source and potential response together. A response to investigate can coexist with unresolved acceptance.

`show --decisions` groups choices that are due, open and changed since a supplied review. Open items aren’t required at the current stage. The tool can’t tell whether one was discussed, so the handoff says so. It summarizes confirmed decisions and shows risk decisions individually. Add `--expand` for confirmed field details. Each named proposal or risk has its own authority. Cite the specific ID or path when obtaining a decision. Validation Plan completion can precede a later evaluation and direction decision.

## Render what the reader needs

```sh
python pd.py render product_vision --dir PACKAGE --output PACKAGE/product_vision.md
python pd.py render opportunity --dir PACKAGE --block decisions
python pd.py render mvp_scope --dir PACKAGE --block scope
python pd.py render mvp_scope --dir PACKAGE --publication PACKAGE/mvp_scope.publication.md --output PACKAGE/mvp_scope.publication.md
```

Start a human publication with its document's `publication_template.md`. Replace the instructions with authored prose. Keep each marker pair on separate lines. The command replaces only the contents between matching markers. Omit `--output` for a preview. The revision block includes the document and its declared upstream sources. When the prose cites an additional canonical document, name it on the opening marker, for example `<!-- pd:revision mvp_scope -->` in Vision. The visible short digest and the full SHA-256 in the block identify exact source bytes. Preserve the canonical files’ line endings across transfers.

Review revised conditions, meaning, and wording before issuing the publication and re-run validation. An optional operational Markdown view is fully generated in template order. Regenerate it from the JSON whenever its source changes. The [fixture directory](tests/fixtures/) contains all eight maintained files for a fictional one-desk library pilot. Start with its [Vision](tests/fixtures/product_vision.publication.md) for the behavior or its [Scope](tests/fixtures/mvp_scope.publication.md) for the commitment.

## Read a 0.2.0 package

```sh
python pd.py validate --partial --records-only --dir tests/fixtures/v0.2.0
python pd.py show OPA-RSK-001.owner_accepted --dir tests/fixtures/v0.2.0
```

The [five bundled schemas](schemas/v0.2.0/) come from [UI Lab revision 6fcd5934](https://github.com/craigholland/lighthouse-ui-lab/tree/6fcd5934a1b2c6374607d09fb25bebf3e682b3b9/docs/repo/core/product_definition). This lets a standalone copy validate older records. To use a separate historical export, pass `validate --schema-dir PATH` with the same directory layout. The tool verifies each schema it reads against the original Git blob identity after normalizing line endings.

Old files stay in their original format. A legacy risk retains its literal Boolean, sources and response. Its acceptance scope is unstructured. Older publications can supply source hashes; their free-form prose and unfamiliar legacy rendering conventions require independent review.
