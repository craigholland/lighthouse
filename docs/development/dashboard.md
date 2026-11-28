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
provider payloads stay private. D01 carries no server, browser assets, provider
collection, listener, live integration or write operations. Later dashboard
tasks add those read-only views and inventory behind the same contract; one
synthetic local adapter test is not operational acceptance.
