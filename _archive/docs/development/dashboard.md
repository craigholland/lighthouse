# Read-only dashboard

The [D01 query boundary](../../src/lighthouse/application/dashboard.py)
accepts one explicitly selected project at a time. It projects configured role
IDs, configuration validity, optional exact-profile activation evidence and
current ledger status. A role ID is not proof anyone is online or working.
Callers can compose several explicit selections; there is no filesystem scan,
implicit project discovery or secondary registry.

The [local sources](../../src/lighthouse/adapters/dashboard_local.py) reuse
the [configuration contract](configuration.md) for v1 and v2. A v2 registration
loads the approved commit's tracked blob through bounded local Git, checking its
digest, the selected checkout and origin, and that the explicit base retains
the same definition. The base is a local observation, not confirmation of the
current remote tip. No working-tree definition, fetch or pin update is used.
A matching normalized activation receipt can report recorded active or inactive;
a missing, mismatched or malformed receipt is unknown. The inactive TOML
schema field does not decide activation.

The selected [ledger](ledger.md) is opened read-only and must already exist in
its supported SQLite format. File, schema and repository mismatches are
unavailable, not idle. A captured profile mismatch makes recorded work
historical and unclassified rather than current for the selected profile.
An initialized empty ledger is idle; a held or interrupted claim remains
visible with its existing uncertainty, including when its binding is stale.
These queries cannot create, migrate or repair a ledger, reconcile work or
admit actions.

[Board projection](../../src/lighthouse/application/dashboard_board.py) uses
supplied evidence, not a workflow engine. Recorded work and provider evidence
stay distinct. Old-head and dismissed reviews do not decide the current head;
a draft/open PR is not execution, approval alone is not merge readiness, and
closure without a merge is not completion. A fresh, complete Issue closure
that disagrees with unfinished recorded work shows both facts as a conflict.
Conflicting or insufficient records
stay unclassified. Source health is independent: a failed refresh with prior
success retains stale data, five minutes without success is stale, and no
success means unavailable. Show partial counts as lower bounds and unavailable
counts as unknown. Observation scope is the explicitly selected repository.

The query returns allowlisted display fields, not raw records or exception
details. Local paths, activation-binding fingerprints, tokens, aliases and raw
provider payloads stay private. The foreground overview consumes these views. The
dashboard implements only
explicit read-only provider observation and no workflow writes. A synthetic
preview is not operational acceptance.


## Start the local overview

On the supported Windows/Python setup, run from your preferred directory with
the installed interpreter:

```powershell
python -m lighthouse dashboard --settings C:/example/private/dashboard.toml
```

Open the printed IPv4 loopback URL, and press Ctrl+C in that terminal to stop.
Use optional --port (1 through 65535) to choose a local port; the default is an
ephemeral port. The browser is not launched automatically, and the dashboard
does not run as a service or poll provider data.

Keep the selection file private. This illustration references existing local
files; it does not copy their policies or configure an integration:

```toml
version = 1
service = "C:/example/private/service.toml"

[[projects]]
id = "demo"
profile = "C:/example/private/demo.toml"
ledger = "C:/example/private/demo.sqlite"
activation = "C:/example/private/demo-activation.json"

# Include this table only for a split v2 binding.
[projects.git]
executable = "C:/example/Git/bin/git.exe"
workspace = "C:/example/private/demo-review"
base = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
```

Use one to 16 explicit selections, each with its existing profile's project ID.
The Git workspace must be the selected v2 binding's review workspace. Omit the
optional activation file when no record exists; missing or unverified evidence is
unknown, not inactive. Only the selected project's files are read on initial
selection, a selector change or manual refresh. A missing ledger remains
unavailable and is never created.

The server exposes only the bundled shell/assets and same-origin GET queries.
It refuses foreign hosts/origins and requires the dashboard request header on
API reads. Browser rendering uses text, does not expose private paths, and
shows per-source health. This
boundary grants no operational approval or write capability.

Each open dashboard tab retains one last-success display snapshot per selected
project/source, in memory only. Failed reads retain previous success and its
timestamp as stale; unknown binding is labelled unverified, and a verified
binding change clears older data for that project. Without prior success the
source is unavailable. Open tabs age labels at five minutes using their local
clock, including when a tab resumes, without reading files or polling providers
in the background. Reloading the page clears its display history.


## Read GitHub on demand

An explicitly selected project's private packet can include an optional
github_read_ref field at project level, before any projects.git table. It is
the name of an independently provisioned read capability in the server process,
using the LIGHTHOUSE_DASHBOARD_READ_ prefix (for example,
LIGHTHOUSE_DASHBOARD_READ_DEMO), not the token itself. The dashboard does not
load App keys, create access, fall back anonymously or resolve that reference
until the user explicitly clicks Refresh GitHub or Inspect selected. Local
configuration, activation and ledger remain useful without the capability.
Never put token values in the packet or commit any real settings.

Refresh reads all-label open Issues (excluding embedded PRs), open PRs
separately, at most one recent closed-PR page for confirmed merges, and the
configured integration branch. Open totals require a complete read; a bounded
partial result is a lower bound and an unavailable result is unknown. Recent
merges are evidence in the sampled page, never a lifetime total. The selected
inspection can read only previously observed numeric resource IDs for the
same verified binding. Reviews are attributed to the configured Lead and
current PR head; old-head, dismissed and other-role records are historical.
An approval alone is not verified merge readiness. A manual/bootstrap Issue
marker is not a ledger work order; a managed association requires matching
recorded work and repository/actor/head evidence.

A single action allows at most 20 fixed GitHub GETs, three seconds per request,
a shared ten-second monotonic deadline, 2,000,000 body bytes per page and
8,000,000 aggregate. The open collections can read up to five 100-item pages.
No retries, redirects, host fallback or durable cache are used. Timeouts cover
connection/TLS, response status/headers and body/framing, not just idle waits.
Expiry interrupts the exact owned socket and discards any late result. An
uncancellable OS DNS call may occupy the one dashboard transport slot until
it returns; while occupied, another manual read fails without sending, and the
expired call cannot open a socket or send a GET. A timed-out, foreign or
contradictory observation is not used as current evidence.
Definition currency compares a fresh branch revision with the existing pin
using available local objects only; a changed or missing definition is never
adopted from GitHub or a working tree. No fetch or profile change is implied.

The UI keeps bounded last-success memory per selected project, verified
binding and source and uses the original observation times after failure.
Reading local sources or switching projects does not refresh GitHub. Neither
the live provider nor any actual credential is used in author verification.


## Workflow board and details

The application assembles six qualified workflow categories and a separate
Unclassified area from selected local/remote observations. Columns describe
last observed or recorded evidence only. A row can show a provider-confirmed
PR merge without claiming completion of a related issue that was not observed.
Unlinked PRs and ambiguous associations retain their actual identities.
Blocked labels count observed open issues bearing the configured label and
are separate from holds on the current existing ledger record.

Enter or Space opens a focused card, and Escape or Close returns focus to
that card when still present. This does not read GitHub. Use the explicit
Inspect on GitHub button to read an already-observed resource. An uninspected
or changed-head PR has unknown review evidence, not a verified empty review
set. Exact-head successful inspection can enrich a card; older or conflicting
evidence remains qualified. There is no per-card sweep.

The server retains already observed display data in memory for the explicit
project and verified binding, with at most 16 detail observations per project.
A new binding discards earlier data; a failed refresh retains its original
timestamps as stale, and a missing resource does not retain an attached
inspection. The browser ages display labels locally without reading a source.
This is not a registry, runtime, or workflow mutation. After reviewed delivery,
an operator-selected real-data check remains separate before feature acceptance.

A newer matching Issue inspection can update its card title, state and label
without changing the earlier inventory totals. Observed closure is not proof
of completion. Failed reinspection qualifies only the affected card and its
retained historical detail as stale and reports the error inside the dialog.
