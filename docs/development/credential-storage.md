# Local GitHub credential storage

Craig selected this simpler protected store for the trusted, single-Owner MVP on
2026-12-07. It replaces OpenBao as the MVP GitHub token store. Existing Owner vault
data remains untouched; there is no automatic export, migration or provider switch.
The contract handoff precedes implementation and actual acceptance in MVP-11.

## Ownership and configuration

Keep the existing application-owned `CredentialStore` Protocol, opaque UUID
references, `GithubTokens` native values and sanitized `CredentialError` behavior.
`CredentialStoreSettings(directory="", key_file="")` is a frozen infrastructure
value with no I/O. B wires it into `RuntimeSettings` from
`LIGHTHOUSE_CREDENTIAL_DIRECTORY` and `LIGHTHOUSE_CREDENTIAL_KEY_FILE`, replacing
OpenBao configuration and the selected adapter.

`EncryptedFileCredentialStore(settings)` uses the already approved
`cryptography.Fernet` implementation. Retain one encrypted record per UUID in the
private persistent directory. Only encrypted token pairs/expiry values go there;
PostgreSQL retains their opaque references, with its existing authoritative
administrative records. Tokens and the installation key never enter SQL, React,
logs, prompts, tracked configuration, image layers or Runtime key files.

The Owner explicitly provisions one random Fernet key outside the token directory
and volume. Backend startup never generates/replaces it or repairs missing setup.
Use owner-only Unix directories/files or restricted Windows ACLs. For Compose,
the operator prepares a directory/volume writable by the nonroot Backend identity;
mount the protected key read-only only into Backend. Node, migrate, frontend and
Caddy receive neither the key nor credential directory. A fixture has its own key
and directory; it never shares the ordinary installation's store.

## Small adapter behavior

Construction performs no I/O. `available` is a cheap readiness hint;
`refresh_availability()` checks key readability/format and directory usability.
It cannot prove that a validly formatted key decrypts existing records. A normal
record read supplies that evidence; no sentinel or authority framework is needed.

Only an absent UUID file in a usable store returns `None`. Missing/unusable
configuration or store, malformed ciphertext, failed decryption and operational
I/O failures raise sanitized `CredentialError`, without secret values or paths.
Never reinterpret failed protection as an absent credential or fall back to plaintext.

Use one process-owned lock for this single Backend writer. Create temporary
ciphertext inside the protected directory, restrict it before writing, flush it
and atomically replace the selected entry. Never persist plaintext temporary files.
Delete is scoped to the selected UUID and idempotent for a genuinely absent entry.
Failure does not prove a mutation had no effect: preserve caller readback,
compensation, refresh claims and uncertain-commit behavior. No SQL scope spans
protected-store I/O; no application Service, Domain entity or public RPC is added.

## Restart, recovery and acceptance

Ordinary Backend/container restart retains the same protected installation key
and encrypted volume. For acceptance, use real encrypted files with synthetic
GitHub and disposable PostgreSQL: save/check/discover/register through the actual
native UI, restart only Backend, then explicitly Check Authorization on the same
account without reconnecting or saving again. The synthetic provider must confirm
the expected token was received without logging it. Account metadata alone does
not prove retained decryption. Verify private permissions/mount scope and that
persisted records contain no plaintext fixture tokens.

Use a few meaningful adapter checks: retention/readback/update/delete, missing
record versus broken setup, wrong key/corruption and restart. Preserve existing
Service/PG workflow checks. Live GitHub authorization/Save remains an explicit
Owner-operated step; synthetic provider evidence is labeled accordingly.

Protect the ciphertext directory and installation key separately during backup.
If either is lost/unusable, provision fresh protected storage and reconnect GitHub
through the existing account flow. Do not automatically rewind rotating tokens
after historical PostgreSQL restore. Runtime credential invalidation and complete
pending-Message review remain the separate
[historical recovery procedure](agent_registry/agent-registry-nodes-communication-spec-v3.md#65-ordinary-restart-versus-historical-restoration).
No automated recovery service, key-generation overlap or rotation subsystem is
required. Stronger credential custody can be reconsidered after MVP.
