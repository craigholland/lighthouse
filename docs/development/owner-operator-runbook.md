# Private Owner operator runbook

This procedure is for the current Lighthouse installation operator. Do not
use a broker or an automated Agent to type a paper code, elevate, approve a
Windows Hello prompt, or restore a database. Prefer a disposable isolated
installation for acceptance; this runbook is not activation approval.

## Native operator and trust

Build the reviewed Windows operator separately from the normal desktop:

    cargo build --locked --release --features owner-operator --bin lighthouse-owner-operator

Open the binary in a private, visible, elevated Windows Console Host with no
redirected handles, transcript, screen sharing or clipboard recording. It
accepts no arguments or secrets in environment variables. Do not record
console output. The fixed control directory is under the system ProgramData
known folder at Lighthouse/owner-control. Verify Administrators ownership,
protected ACL, SYSTEM and Administrators write access, and ordinary read-only
access. In Compose, mount that directory read-only, not an individual inode.

Use PROVISION-TRUST only with the reviewed public backend CA PEM and its
independently verified file SHA-256. The leaf must identify 127.0.0.1 for the
native app and backend for the Caddy health upstream. The API private key
belongs in its separate backend-only secret, never the control directory.
If the operator rejects a pre-existing directory or CA, investigate; do not
relax its ACL or redirect the app. Keep the host copy of the current
protected control record separately from the database or vault snapshot.

## PostgreSQL runtime prerequisite

On a newly initialized database, the role initializer grants the runtime
role permission to measure the PostgreSQL system identifier. It does not
rerun on an existing volume. Before an independently approved deployment
onto an existing or restored database, a PostgreSQL administrator must
verify or apply this narrow grant in the intended Lighthouse database:

    GRANT EXECUTE ON FUNCTION pg_catalog.pg_control_system() TO lighthouse_runtime;

Verify that the runtime role can read the system identifier and the current
database OID without superuser or ownership privileges. Do not grant the
permission to PUBLIC, and do not give the application an administrator
login. Missing measurement authority must hold Owner admission closed.

## Bootstrap and current paper authority

Choose BOOTSTRAP only for an explicitly new uninitialized installation.
Verify the measured PostgreSQL system identifier and database OID in the
controlled database shell. Do not infer either from backup filenames or old
records. Write the generated 256-bit recovery code on paper and re-enter it
in the hidden prompt to confirm custody before continuing. Keep a separate
secured copy, replace both on confirmed recovery, and never save plaintext
in a file or conversation. After the verified commit and matching external
state are confirmed, sign in using the normal packaged application.

RECOVER requires the current paper code. It enrolls and separately verifies
a new platform credential, advances the authority epoch, and retires old
authenticators, Sessions and pending login challenges. For a latched restored
instance, provide the measured replacement PostgreSQL identity. Verify the
new authority before deleting any known unused candidate, and never delete a
credential on an uncertain result. If the console closes before finalization,
choose CONFIRM-ENROLLMENT with the **new** paper code. It verifies the exact
scoped receipt read-only and never repeats Finish or opens Windows Hello.
If the backend confirms no completion and the exact prepared attempt has
expired, RETIRE-ENROLLMENT requires that attempt's paper code and, for a
recovery, the existing current code. It retires only expired uncommitted
journal authority, retaining audit and leaving ordinary access blocked.
Use a fresh explicit bootstrap or recovery afterwards. Do not terminate a
known committed operation, manually edit protected records, or delete an
unconfirmed authenticator. If a local stage, durable journal, or receipt is
missing or mismatched, hold for a separately reviewed recovery plan.

## Preparing a coordinated restore

1. Identify the reviewed source manifest and **separate** target project,
   PostgreSQL, vault and audit volumes. Preserve the current protected control
   record outside those snapshots and retain current audited evidence. Do not
   copy an old ready control record into the target.
2. With the current service still answering, in the elevated operator choose
   PREPARE-RESTORE, verify the current paper code locally, and explicitly confirm
   FENCE. The operator stores a scoped intent, confirms the audited DB guard,
   and flushes the external recovery-required latch. It does not restore or
   stop services. If acknowledgement is lost, the exact intent plus current
   paper code can read that receipt without repeating a write. If it cannot
   confirm the fence, stop and investigate; this is not permission to proceed.
3. Verify all backend and maintenance writers are stopped and remain stopped
   while replacing stores. Only after the durable latch and verified
   quiescence use the separate-volume sequence in
   [Coordinated backup and restore](openbao.md#coordinated-backup-and-restore).
4. Verify the replacement PostgreSQL and vault identities, reviewed runtime
   grants and backup integrity. Start only the bounded recovery path. The
   backend must reject historical Owner credentials, sessions and ceremonies
   even if a restored row is historically active. Run RECOVER with the current
   paper authority and the measured target PostgreSQL identity. Do not reopen
   ordinary operations until the new credential, authority epoch and audited
   receipt match durable external state. Reconcile vault references separately.
5. Retain receipts and report which history could not be recovered. A backup
   predating later audit events does not contain them. This procedure does not
   detect arbitrary administrator edits or whole-host rollback of every trust
   anchor.

If the running service cannot prepare the database fence, do not use this
binary to bypass it or proceed from a missing acknowledgement. A separately
reviewed, all-writers-stopped recovery plan is required. Successful unit tests
or read-only status do not establish interactive or actual restore acceptance.
