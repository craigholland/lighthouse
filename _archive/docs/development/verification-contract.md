# Lighthouse Verification Contract

## Current scope

The project contains governing documentation and an installable Python CLI
foundation. Verification commands below remain offline. The [T01 capability
report](../../experiments/codex-review/README.md) separately records one exact-head,
owner-authorized live proof and COMMENT. This contract grants no live authority.
No production orchestration or CI is configured.

Run the following commands from the repository root in PowerShell. A failed
command is a failed check. Record the checked commit and working-tree state in
the PR; describe self-review as self-review.

## Selecting applicable checks

Craig approved proportional verification in the 2026-11-25 recovery amendment.
This selection policy takes effect after that documentation PR merges. The
commands below remain the runnable recipes; they are not a requirement to rebuild
two environments for every edit. Classify the change and record the selected
scope and rationale before claiming verification.

| Checkpoint/change | Required evidence |
| --- | --- |
| Documentation only | Whitespace and Markdown-target checks below; review links, meaning and consistency with approved requirements. No Python rebuild or runtime suite solely for prose. |
| Iterative implementation/revision | Focused behavioral tests, regressions for changed contracts and adjacent callers, and applicable Ruff/mypy checks. Exercise real composition when wiring changes. |
| Integration/merge checkpoint | Full applicable behavior suite and configured lint/type checks for the delivered responsibility and affected consumers; installed CLI smoke when entry/packaging behavior is affected. Independent review covers the assembled delivery. |
| First environment baseline; Python/dependency/lock/build/packaging changes | Two fresh installations using the recipes below, matching package versions, dependency checks and outside-checkout installed CLI checks. |
| Native/interpreter/environment-sensitive changes | Verify each affected supported target at its acceptance checkpoint; use the second environment when it exercises a relevant difference or an explicit target contract requires it. Identical venvs do not establish another OS or interpreter target. |
| Live activation/production deployment | Separate target/access approval and applicable integration/operational checks. Never obtain live evidence by expanding an ordinary test run. |

Full applicable verification does not mean rerunning unrelated frozen experiments.
Conversely, a small diff does not excuse a contract regression. Add negative tests
for real invariants and demonstrated failures, not every imagined edge case.
Broader outage/restart/operational matrices may follow feasibility; durable
duplicate protection, uncertain-outcome holds, secret isolation and bounded cleanup
for actual launched processes remain mandatory at the relevant boundary.

Existing captured Issue/experiment-specific required checks remain binding until
explicitly amended; this policy does not retroactively waive them or reclassify
earlier failures. In particular, it does not accept PR #15's submitted repair.
For later revisions, inspect the delta, identify which earlier results remain
applicable and refresh invalidated checks. Record each actual checked commit;
an earlier pass is never a pass of modified code. Evidence-only changes need
their own documentation checks and delta assessment. Self-verification is not
independent review, and no local check is CI or hosted connectivity evidence.

## Documentation checks

For an uncommitted change, check whitespace with:

```powershell
git diff --check
git diff --cached --check
```

For a committed task branch targeting `development`, check the whole PR change:

```powershell
git diff --check origin/development...HEAD
```

Check local Markdown file targets with this block. It covers the root entry
points and documentation tree, skips external URLs and same-file fragments,
and checks file or directory existence. Heading anchors and link meaning still
require review.

```powershell
$markdownFiles = @('README.md', 'AGENTS.md', '__ai__.md')
$markdownFiles += @(Get-ChildItem -LiteralPath 'docs' -Recurse -File -Filter '*.md' |
    Select-Object -ExpandProperty FullName)
$markdownFiles += @('experiments/codex-review/README.md', 'experiments/codex-review/__ai__.md')
$brokenLinks = @(
    foreach ($file in $markdownFiles) {
        $resolved = (Get-Item -LiteralPath $file).FullName
        $content = Get-Content -Raw -LiteralPath $resolved
        foreach ($match in [regex]::Matches($content, '(?<!!)\[[^\]]+\]\(([^)]+)\)')) {
            $target = ($match.Groups[1].Value -split '#', 2)[0]
            if (-not $target -or $target -match '^[A-Za-z][A-Za-z0-9+.-]*:') {
                continue
            }
            $destination = Join-Path (Split-Path -Parent $resolved) $target
            if (-not (Test-Path -LiteralPath $destination)) {
                '{0}: {1}' -f $file, $target
            }
        }
    }
)
if ($brokenLinks.Count -gt 0) {
    $brokenLinks
    throw 'Broken Markdown file targets.'
}
Write-Output ('Markdown file targets: PASS ({0} documents)' -f $markdownFiles.Count)
```

For standards adoption or later standards updates, compare the complete change
with the approved source and explicitly authorized adaptations. Review each
affected document as a whole to confirm its meaning remains intact. Architecture
and planning documents must preserve the distinction between observed capability,
approved design, unproven candidates and bounded implementation authority.

## Windows Python foundation

Use existing CPython 3.14.x on Windows AMD64. From the repository root, create
a fresh `.venv` with that interpreter (`python -m venv .venv`). Run:

```powershell
.\.venv\Scripts\python.exe --version
.\.venv\Scripts\python.exe -m pip install --no-deps -r requirements-dev.lock
.\.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.\.venv\Scripts\python.exe -m lighthouse --help
.\.venv\Scripts\python.exe -m lighthouse --version
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy src/lighthouse
```

Use a second, fresh venv created by the same interpreter in a new temporary
directory outside the checkout. Run the same commands from the checkout with
that venv's absolute Python path. Compare the two `python -m pip list
--format=freeze` outputs by package and version; they must match. Also use the
second venv from outside the repository root to run both `python -m lighthouse
--help` and `python -m lighthouse --version`, without changing `PYTHONPATH`.
Verify an invalid argument exits nonzero. Tests exercise these installed CLI
paths and guard against integration side effects. For the dashboard packaging
checkpoint, verify the real installed command from outside the checkout with
synthetic settings and confirm it serves its HTML, CSS, JavaScript and one
selected local query; stop the test server. Inspect the rendered shell in a
real browser at recorded dimensions using synthetic sources only. When changing
dashboard freshness behavior, also run node --test tests/dashboard_freshness.test.cjs
with an existing Node interpreter (no npm packages or installed runtime dependency).

Record the exact checks and exit statuses, interpreter and tool versions,
checked commit and tree state, and current review head in the PR. This is local
verification, not CI or evidence of a live integration.

### Regenerate the development lock deliberately

In a clean scratch venv on the supported target, use the pip version pinned in
the current lock (or review an intentional change to that pin). Resolve the
build requirements and development extras listed in `pyproject.toml`, including
their dependencies, against a trusted package index. Do not install Lighthouse
in this resolver venv. Capture `python -m pip list --format=freeze`, review
the resulting versions including pip and transitive dependencies, and update
`requirements-dev.lock` with exact pins only. Update the declared direct
requirements if their pins change. Never include local paths, credential-bearing
index URLs, or editable entries. Validate by repeating the two fresh installs
and checks above. This establishes version repeatability on the documented
target, not a byte-identical or offline build guarantee.

## Offline Codex review experiment

From the repository root on Windows AMD64 with existing CPython 3.14.x, use
a fresh experiment venv. The lock is separate from the foundation lock.

```powershell
python -m venv experiments/codex-review/.venv
.\experiments\codex-review\.venv\Scripts\python.exe -m pip install --no-deps -r experiments/codex-review/requirements.lock
.\experiments\codex-review\.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .
.\experiments\codex-review\.venv\Scripts\python.exe -m pip check
.\experiments\codex-review\.venv\Scripts\python.exe -m pytest -q tests experiments/codex-review
.\experiments\codex-review\.venv\Scripts\python.exe -m ruff check .
.\experiments\codex-review\.venv\Scripts\python.exe -m mypy src/lighthouse experiments/codex-review
.\experiments\codex-review\.venv\Scripts\python.exe experiments/codex-review/proof.py --help
.\experiments\codex-review\.venv\Scripts\python.exe experiments/codex-review/proof.py --dry-run
git diff --check origin/development...HEAD
git diff --cached --check
```

Retain the foundation installed-module smoke from outside the checkout. The
experiment's SDK package is installed for offline schema verification only.
Do not run an executable from its runtime package. Any requests for a live
runtime launch, sign-in, approval, real review or publication are out of
scope here. The [experiment report](../../experiments/codex-review/README.md)
distinguishes fake coverage from the completed one-use live proof. Its consumed
packet is not approval for another run.

The experiment test suite includes fake-clock role-cutoff and authenticated
attestation tests, and on Windows one harmless Python-only Job Object test.
The fixture verifies local containment and shutdown, never an SDK or remote
provider lifecycle. The ordinary CLI does not start subprocesses.

The same offline suite exercises the operator entry and private child roles
through injected job, transport and SDK doubles. Do not supply real operator
settings or execute the opt-in entry as part of preparation verification.

For the offline startup diagnostics, cover startup, initialization/runtime,
managed account, thread start and policy/identity validation, permission hold
and SDK close failure using fresh synthetic inputs. Verify private records are
correlated to dispatch, exact head and packet digest, and the primary reason is
present before close and unchanged if close fails. Assert no review intent,
model call or publisher effect on these early holds. Tool discovery checks
must use installed source or inert package metadata only; do not execute the
bundled runtime.

For the separate checkout proof, inject fake Git and SDK responses. Include
absent thread Git metadata with valid proof; reject conflicting metadata,
wrong root/origin/head/cwd, dirty review content, unavailable or malformed
tool results, stale proof before dispatch, and elapsed time. The private
`git_executable` setting is not an authorization record or model input. No
real SDK or external Git discovery is needed in these fixtures.

Snapshot boundary verification must exercise the exact immutable bytes through the inert load_request preflight, entry, private stage and typed fake SDK. Cover prepared sizes, each inclusive UTF-8 byte cap, one byte over, invalid encoding/hash/text, no initial claim or role for rejected inputs, complete input delivery for accepted bytes, and a fixed private correlated rejection after copied-input drift. Never use real operator settings, snapshots or credentials.

For pinned initialize metadata, run the public JSONL startup request
against an inert wire through the wrapper and worker. Verify matching
public userAgent-only build metadata reaches only typed fake gates, and
missing, malformed, prerelease, mismatched or contradictory metadata
cannot reach account, thread or review activity. The correlated fixed
initialization failure must survive a fake close failure. Do not read a
private SDK version attribute or use the client-requested version as
runtime evidence.

For review collection, inject inert JSONL byte streams/process factories
through the assembled adapter, worker and private stage. Compare the pinned
SDK's actual pre-acknowledgement notification loss with the public wire
retaining source-shaped matching item/completion signals in that order.
Exercise post-acknowledgement/interleaved orders, terminal with no items,
no parent turn/started, foreign/duplicate/conflicting IDs or output, missing
and fallback output, malformed frames, count/byte overflow, server errors,
EOF, permission before acknowledgement and during blocking collection,
deadlines, exact interruption and failed cleanup. Assert no replay,
no publication on holds and no bypass of parent-confirmed shutdown even
for an exact terminal and private completion. Do not inspect existing
private history, start the actual runtime or infer the old mismatching ID.

For the custom-target budget, synthetic request, acknowledgement
userMessage and enteredReviewMode must share the same complete target.
Exercise at least 383,589 raw input bytes with escaping and multibyte
text, accepted raw and encoded boundaries, and the first unsupported
encoding. Verify outgoing thread/review envelope sizes and both known
pinned echoes before verifier/claim, with no provider imports in inert
entry. Test raw-frame, retained-projection and event-count limits
separately. The sixth observed overflow is not raw provider-frame evidence.
