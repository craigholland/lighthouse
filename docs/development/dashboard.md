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
provider payloads stay private. The foreground D02 overview consumes these views. D02 does not implement
provider collection, live integration or write operations. A synthetic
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
shows per-source health; GitHub counts remain unavailable until D03. This
boundary grants no operational approval or write capability.

Each open dashboard tab retains one last-success display snapshot per selected
project/source, in memory only. Failed reads retain previous success and its
timestamp as stale; unknown binding is labelled unverified, and a verified
binding change clears older data for that project. Without prior success the
source is unavailable. Open tabs age labels at five minutes using their local
clock, including when a tab resumes, without reading files or polling providers
in the background. Reloading the page clears its display history.
