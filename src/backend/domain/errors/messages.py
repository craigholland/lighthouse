"""Centralize human-readable Python failure text without changing error semantics.

Keep exception classes in their concept-owned modules. Machine-readable codes,
status enums and transport metadata remain owned by their existing contracts.
Messages describe failure conditions, never implementation task or PR identifiers.
Templates use named placeholders and accept only already-approved safe context;
never include credentials or raw provider/storage diagnostics.
"""

# Names describe conditions concisely: CONV, RESP, MSG, CRED, CONFIG, OBS and DB.

# CommunicationDeniedError
ROLE_OP_DENIED = "Current ProjectRole does not permit this operation"
DELIVERY_METADATA_MISMATCH = (
    "Delivery metadata does not preserve the pending Message"
)
MSG_EVIDENCE_UNAVAILABLE = "Message evidence is no longer available"
MSG_RETRY_INELIGIBLE = "Message is not eligible for a safe retry"
MSG_SENDER_MISMATCH = "Message sender does not match current authority"
MSG_MILESTONE_MISMATCH = (
    "New evidence does not preserve the retained Message milestones"
)
OUTCOME_OFFER_STALE = "Outcome describes an earlier offer"
OUTCOME_REFUSAL_REQUIRES_INPUT = "Only a new-input offer can be reported as not accepted"
OUTCOME_HANDOFF_MISMATCH = (
    "Outcome does not match the Runtime's retained handoff"
)
PENDING_MSG_UNAVAILABLE = "Pending Message is no longer available"
ROLE_READ_DENIED = "ProjectRole does not permit reading Messages"
PROJECT_INACTIVE = "Project is inactive"
RECEIPT_ATTEMPT_MISMATCH = (
    "Receipt does not match an authorized recorded attempt"
)
REPLACEMENT_RUNTIME_DISABLED = "Replacement Runtime is not enabled"
RUNTIME_AUTHORITY_CHANGED = "Runtime authority changed"
RUNTIME_DISABLED = "Runtime is not enabled"
AUTHORITY_SOURCE_REQUIRED = "Supply one authenticated authority"

# CommunicationNotFoundError
OWNER_INBOX_MSG_NOT_FOUND = "Owner inbox Message does not exist"
PROJECT_NOT_FOUND = "Project does not exist"
RECIPIENT_PROJECT_MISMATCH = "Recipient role does not belong to this Project"
REPLY_NOT_VISIBLE = "Reply target is not visible in this Project"
ROLE_ASSIGN_NOT_FOUND = "RoleAssignment does not exist"
ROLE_OR_RUNTIME_NOT_FOUND = "Role or Runtime does not exist"
SENT_MSG_NOT_FOUND = "Sent Message does not exist"
SENT_MSG_NOT_VISIBLE = "Sent Message is not visible to this role"

# ConversationResetRequiredError
CONV_REVISION_AHEAD = "Conversation revision is beyond retained history"
CONV_VIEW_RESET_REQUIRED = (
    "Conversation view changed; replay from an empty cursor"
)

# CredentialDownloadUnavailableError
CRED_NOT_CURRENT = "credential is no longer current"
CRED_DOWNLOAD_UNAVAILABLE = (
    "native download is unavailable; replace the credential"
)
CRED_DOWNLOAD_LIMIT = (
    "pending native downloads are full; replace when a slot is free"
)

# GitHub / protected credentials — CredentialError
CRED_ROTATION_RETAIN_FAILED = "Rotated credential retention failed"
CRED_STORE_CONFIG_UNAVAILABLE = "Protected credential configuration is unavailable"
CRED_DELETE_UNCONFIRMED = "Protected credential deletion could not be confirmed"
CRED_READ_FAILED = "Protected credential read failed"
CRED_REF_INVALID = "Protected credential reference is invalid"
CRED_RETAIN_UNCONFIRMED = (
    "Protected credential retention could not be confirmed"
)
CRED_VALUE_INVALID = "Protected credential value is invalid"
CRED_WRITE_UNCONFIRMED = "Protected credential write could not be confirmed"

# GitHub / protected credential warning
PREVIOUS_CRED_CLEANUP_WARNING = "New authorization was retained, but previous protected credential cleanup requires attention."

# DeliveryUnavailableError
CONV_NOTIFY_UNAVAILABLE = "Conversation notification unavailable"
CONV_SUB_UNAVAILABLE = "Conversation subscription unavailable"
CONV_WAKEUP_NOT_CONFIGURED = "Conversation wake-ups are not configured"
HOST_BUSY_BEFORE_HANDOFF = "Host busy before accepting its first offer"

# Dot subscription errors
DOT_CALLBACK_CONFLICT = "A different Dot callback is already active"
DOT_CHALLENGE_UNVERIFIED = "Dot callback challenge could not be verified"
DOT_CALLBACK_CRED_INVALID = "Invalid Dot callback credentials"
DOT_SUB_UNSUPPORTED = "Unsupported Dot subscription"

# HTTPException
BACKEND_DB_NOT_READY = "Backend database is not ready"
CRED_CAPABILITY_UNAVAILABLE = "Protected credential capability is unavailable"

# LocalInstallationAssociationError
LOCAL_NODE_MACHINE_MISMATCH = "the local Node must reference the local Machine"

# LookupError
REPO_ACCOUNT_NOT_FOUND = "Repo Account does not exist"

# MessageConflictError
MSG_UID_CONFLICT = "Message UID already identifies a different Message"
MSG_UID_CONTENT_CONFLICT = "Message UID already identifies different content"

# MessageInvariantError
ASSIGN_TIME_UTC_REQUIRED = "Assignment timestamps must be timezone-aware UTC"
MSG_TIME_UTC_REQUIRED = "Communication timestamps must be timezone-aware UTC"
DELIVERY_BEFORE_ACCEPT = "Delivery cannot predate Node acceptance"
ENVELOPE_DELETE_DENIED = "Envelope fields cannot be deleted"
ENVELOPE_MILESTONE_MISMATCH = "Envelope status and milestone timestamps disagree"
HOST_RECEIPT_MISMATCH = (
    "Host evidence does not correlate to this offered Message"
)
OWNER_TO_OWNER_UNSUPPORTED = "Owner-to-Owner Project messaging is unsupported"
PARTICIPANT_INVALID = "Participant must identify Owner or one ProjectRole"
READ_BEFORE_DELIVERY = "Read cannot predate established delivery"
DELIVERY_CLAIM_UNCONFIRMED = "Node claim outcome is unconfirmed; no further input will be offered by this loop"
HOST_DELIVERY_UNCONFIRMED = "Host accepted input; Node delivery confirmation was not established"
RECEIPT_BEFORE_ACCEPT = "Receipt cannot predate Node acceptance"
RELEASE_BEFORE_ASSIGN = "Role release cannot predate assignment"
ENVELOPE_MUTATION_DENIED = "Use Envelope milestone methods; its Message is fixed"

# NodeUnavailableError
CHALLENGE_STORE_FAILED = "Challenge could not be stored"
LOCAL_NODE_ID_CHANGED = "local Node identity changed; reconcile startup"
LOCAL_NODE_ID_UNAVAILABLE = "Local Node identity is unavailable"
LOCAL_NODE_INIT_REQUIRED = "Local Node initialization is required"
LOCAL_NODE_START_UNINITIALIZED = "Local Node must be initialized before startup"
NODE_AUTHORITY_CLEAR_UNCONFIRMED = "Node authority clearing could not be confirmed"
NODE_HTTP_START_FAILED = "Node HTTP listener did not start"
NODE_NOT_READY = "Node is not ready for Runtime operations"
NODE_PROOF_UNAVAILABLE = "Node proof query is unavailable"
NODE_EVIDENCE_MISMATCH = "Node returned mismatched evidence"
NODE_RECONCILE_UNCONFIRMED = "Node startup reconciliation could not be confirmed"
PG_AUTHORITY_UNAVAILABLE = "PostgreSQL authority is unavailable"
PG_PROOF_UNAVAILABLE = "PostgreSQL proof evidence is unavailable"
REDIS_CHALLENGE_INVALID = "Redis challenge state is invalid"
REDIS_RECONCILE_FAILED = "Redis presence reconciliation failed"
REDIS_PRESENCE_UNAVAILABLE = "Redis presence unavailable"
REDIS_SESSION_INVALID = "Redis Session state is invalid"
RUNTIME_NODE_ID_UNAVAILABLE = "local Node identity is unavailable"
RUNTIME_PROOF_COMMIT_UNCONFIRMED = "Runtime possession commit could not be confirmed"
RUNTIME_SIGNATURE_UNAVAILABLE = "Runtime signature verification is unavailable"
SUSPENDED_RUNTIME_CLEANUP_MISSING = "Suspended Runtime cleanup is not configured"

# NotImplementedError

# ObservationInvariantError
OBS_TIME_UTC_REQUIRED = "Observation requires timezone-aware UTC"

# ObservationUnavailableError
RUNTIME_OBS_STORE_FAILED = "Runtime observation could not be stored"
RUNTIME_OBS_UNVERIFIABLE = "Runtime observation is unverifiable"

# PersistenceError
PERSISTENCE_UNCONFIRMED = "Persistence could not be confirmed"

# RegistryConflictError
CRED_SUMMARY_STALE = "credential changed; refresh the summary"
CRED_AUTHORITY_INVALID = "current credential cannot establish authority"
LOCAL_INSTALL_INIT_REQUIRED = "initialize the local installation first"
LIFECYCLE_TIME_UTC_REQUIRED = "Lifecycle transition requires timezone-aware UTC"
LIFECYCLE_CLOCK_NOT_ADVANCED = (
    "Lifecycle transition timestamp must advance; retry after the clock advances"
)
LOCAL_INSTALL_EXISTS = "local installation already exists"
NODE_MODE_AUDIT_MISSING = "Node mode audit is not configured"
ROLE_ID_EXISTS = "ProjectRole identity is already present"
PROJECT_AUDIT_MISSING = "Project lifecycle audit is not configured"
PUBLIC_CRED_IMMUTABLE = "public credential facts are immutable"
REGISTRY_ID_EXISTS = "registry identity already exists"
REPLACEMENT_RUNTIME_ASSIGNED = "Replacement Runtime already has an open assignment"
RETIRED_RUNTIME_CRED_DENIED = "retired Runtime cannot receive credentials"
RETIRED_RUNTIME_TERMINAL = "Retired Runtime lifecycle is terminal"
ROLE_ASSIGN_STALE = "RoleAssignment changed; refresh before replacing"
ROLE_ASSIGN_CLOSED = "RoleAssignment is no longer open"
ROLE_OR_RUNTIME_ASSIGNED = "Role or Runtime already has an open assignment"
RUNTIME_ASSOC_IMMUTABLE = "Runtime associations are immutable"
RUNTIME_REACTIVATION_STALE = "Runtime changed during reactivation; refresh"
RUNTIME_RETIREMENT_NOT_CONFIGURED = "Runtime retirement participation is not configured"
RUNTIME_SUSPENSION_STALE = "Runtime suspended transition changed"
SAVED_CRED_STALE = "saved credential is no longer current"

# RegistryNotFoundError
AGENT_NOT_FOUND = "Agent does not exist"
CRED_NOT_FOUND = "credential does not exist"
NODE_NOT_FOUND = "Node does not exist"
RUNTIME_NODE_MISMATCH = "Runtime does not belong to the local Node"
RUNTIME_NOT_FOUND = "Runtime does not exist"

# RuntimeAccessDeniedError
AUTH_CHALLENGE_EXPIRED = "authentication challenge expired"
AUTH_CHALLENGE_UNAVAILABLE = "authentication challenge is unavailable"
AUTH_CRED_CHANGED = "credential changed during authentication"
RUNTIME_AUTH_SUSPENDED = "new Runtime authentication is suspended"
RUNTIME_AUTHORITY_STALE = "Runtime credential or participation is not current"
RUNTIME_PROOF_UNVERIFIED = "Runtime proof could not be verified"
SESSION_RENEW_DENIED = "Runtime Session cannot be renewed"
OBS_SESSION_CHANGED = "Runtime Session changed before observation storage"
ACCESS_SESSION_CHANGED = "Runtime Session changed during access admission"
SESSION_EXPIRED = "Runtime Session is expired or unavailable"
SESSION_NOT_CURRENT = "Runtime Session is no longer current"

# RuntimeError
DB_TXN_UNMANAGED = "An unmanaged database transaction already exists"
TXN_ROLLBACK_REQUIRED = "A nested failure requires transaction rollback"
TXN_READ_ONLY = "A write scope cannot join a read-only transaction"
CLAUDE_BOOTSTRAP_FAILED = "Claude bootstrap did not succeed"
WORK_CONFIG_INVALID = "Provide a private work configuration with fixed executable arguments and a finite timeout"
CLAUDE_WORK_PATH_BOUNDARY = "Read and Edit are limited to existing files inside the selected workspace"
WORK_CHECK_UNAVAILABLE = "The configured workspace check is unavailable"
WORK_CHECK_TIMED_OUT = "The configured workspace check timed out"
WORK_CHECK_UNSETTLED = "The workspace check did not settle; stop before accepting more input"
LM_WORK_ARGUMENTS = "The local work tool received invalid arguments"
LM_WORK_PATH = "Use a relative path to a bounded UTF-8 text file inside the configured workspace"
LM_WORK_EDIT_INVALID = "Edit requires an exact unique old text and a bounded, different replacement"
LM_WORK_EDIT_UNCERTAIN = "The local workspace edit could not be confirmed; do not replay it"
CLAUDE_TURN_LIMIT_REACHED = "Claude reached its turn limit; work is incomplete. Awaiting a new explicit task"
CLAUDE_BUDGET_EXHAUSTED = "Claude budget is exhausted. Resume explicitly with the same context and an approved budget"
CLAUDE_RESULT_INCOMPLETE = "Claude did not return a terminal result"
CLAUDE_CONTEXT_NOT_REUSABLE = (
    "Claude SDK operation ended without a reusable context"
)
CLAUDE_CONTEXT_UNVERIFIED = "Dedicated Claude context could not be verified"
REPO_TXN_REQUIRED = "Repository access requires an explicit transaction"
TXN_WORKER_MISMATCH = "Transaction capability cannot cross workers"

# RuntimeKeyGenerationError
RUNTIME_KEY_GEN_UNAVAILABLE = "Runtime key generation unavailable"

# AppServerUnavailable / Runtime adapter
CODEX_APP_START_FAILED = "Codex App Server could not start"
CODEX_FRAME_TOO_LARGE = "Codex request exceeds the frame limit"
CODEX_REQUEST_UNCONFIRMED = "Codex App Server request outcome is unknown"
CODEX_APP_UNAVAILABLE = "Codex App Server is unavailable or needs operator attention"
CODEX_REQUEST_REJECTED = "Codex App Server rejected the request"
CODEX_INPUT_CLOSED = "Codex App Server input boundary closed"
CODEX_CONTEXT_UNCONFIRMED = "Codex context identity could not be confirmed"
CODEX_CONTEXT_NOT_ESTABLISHED = "Dedicated Codex context identity could not be established"
CODEX_INPUT_UNCONFIRMED = "Host input acceptance is uncertain; the original attempt remains pending"

# SystemExit
CLAUDE_TASK_LIMIT_INVALID = "Finite positive Claude task and turn limits are required"
CLAUDE_RUNTIME_STOPPED = (
    "Claude Runtime stopped; check the private profile, SDK setup, and verified Node authority"
)
CODEX_NODE_RPC_STOPPED = "Codex Runtime stopped at Node RPC: {status}"
CODEX_STARTUP_FAILED = (
    "Codex Runtime stopped: check local provisioning and verified TLS"
)
CODEX_RUNTIME_STOPPED = "Codex Runtime stopped: {reason}"
CODEX_HISTORY_MALFORMED = "Retained Codex input history is incomplete or malformed"
CODEX_HISTORY_CONFLICT = "Retained Lighthouse input does not match this offer"
CODEX_HISTORY_TIMEOUT = "Retained Codex input lookup timed out"
CODEX_WORKSPACE_POLICY_UNVERIFIED = "Codex workspace-write policy could not be verified"
DOT_CALLBACK_UNCONFIRMED = "Dot callback outcome unconfirmed"
DOT_RUNTIME_STOPPED = (
    "Dot Runtime stopped: local startup or Node participation could not be confirmed"
)
NODE_STARTUP_FAILED = (
    "Lighthouse Node could not start: check private configuration, schema, Redis and listeners"
)
STDIO_AUTHORITY_UNAVAILABLE = (
    "Lighthouse stdio bridge could not establish Runtime authority"
)

# TimeoutError
CALLBACK_TIMEOUT = "Callback deadline elapsed"

# Transport errors
RPC_CAPACITY_LIMIT = "Concurrent RPC limit exceeded!"
NODE_CONV_WATCH_UNAVAILABLE = "Node conversation watch is unavailable"
CONV_WATCH_ACTIVE = "Another conversation watch is already active"
BACKEND_AUTH_REQUIRED = "Backend service authentication required"
COMM_UNCONFIRMED = "Communication could not be confirmed"
COMM_UNAUTHORIZED = "Communication is not authorized"
COMM_OUTCOME_UNCONFIRMED = "Communication outcome could not be confirmed"
COMM_REQ_DENIED = "Communication request is invalid or not authorized"
COMM_TOOL_REQ_INVALID = "Communication tool request is invalid or too large"
BACKEND_AUTHORITY_REQUIRED = "Current Backend authority is required"
COMM_AUTHORITY_REQUIRED = "Current communication authority is required"
PARTICIPATION_DENIED = (
    "Current participation does not authorize this operation"
)
RUNTIME_AUTHORITY_UNCONFIRMED = "Current Runtime authority could not be established"
RUNTIME_AUTHORITY_REQUIRED = "Current Runtime authority is required"
CLAUDE_CONTEXT_NOT_VERIFIED = "Dedicated Claude context is not verified"
DESKTOP_REQ_FAILED = "Desktop request could not be completed"
DOT_SUB_INACTIVE = "Dot subscription is not active"
HISTORY_RESP_EXCEED_LIMIT = (
    "History exceeds the response limit; request fewer records"
)
COMM_ARGS_INVALID = "Invalid communication arguments"
COMM_REQ_INVALID = "Invalid communication request"
ENROLL_INPUT_INVALID = "Invalid enrollment input"
NODE_ADMIN_INPUT_INVALID = "Invalid Node administration input"
NODE_REQ_MALFORMED = "Malformed Node request"
MSG_UID_CONFLICT_RESP = "Message UID identifies a different Message"
NATIVE_AUTH_REQUIRED = "Native client authentication is required"
ENROLL_OP_FAILED = "Native enrollment operation failed"
NODE_ADMIN_TIMEOUT = "Node administration deadline elapsed"
NODE_ADMIN_NOT_CONFIGURED = "Node administration is not configured"
NODE_ADMIN_OUTCOME_UNCONFIRMED = "Node administration outcome is unconfirmed"
NODE_AUTHORITY_UNAVAILABLE = "Node authority is unavailable"
NODE_COMM_NOT_CONFIGURED = "Node communications are not configured"
NODE_COMM_OUTCOME_UNCONFIRMED = "Node communication outcome could not be confirmed"
NODE_REQ_TIMEOUT = "Node request deadline has elapsed"
PARTICIPATION_UNAUTHORIZED = "Participation is not authorized"
DOT_PRIVATE_TRANSPORT_REQUIRED = "Private Dot transport required"
NODE_MODE_REFRESH_REQUIRED = "Refresh Node status before changing mode"
REGISTRY_REFRESH_REQUIRED = (
    "Refresh registry state before deciding whether to replace"
)
LOCAL_ID_NOT_FOUND = "Registered local identity not found"
REGISTRY_ID_NOT_FOUND = "Registry identity not found"
REGISTRY_IO_UNCONFIRMED = "Registry write or read could not be confirmed"
COMM_NOT_FOUND = "Requested communication is not available"
RESP_EXCEED_LIMIT = "Response exceeds the limit; request fewer records"
RUNTIME_KEY_GEN_UNAVAILABLE_RESP = "Runtime key generation is unavailable"
RUNTIME_OBS_UNAVAILABLE = "Runtime observation is unavailable"
WATCH_TIMEOUT = "Watch deadline elapsed"

# TypeError
PROJECT_CREATE_TYPE_REQUIRED = "project must be a ProjectCreate"
PROJECT_UPDATE_TYPE_REQUIRED = "project must be a ProjectUpdate"
PROJECT_CREATE_INPUT_CONFLICT = "provide either ProjectCreate or individual fields"
PROJECT_STATE_TYPE_REQUIRED = "state must be a ProjectState or None"

# ValueError
DB_SOURCE_AMBIGUOUS = "Ambiguous database source"
ED25519_KEY_REQUIRED = "An Ed25519 Runtime key is required"
OBS_LIMIT_100 = (
    "At most 100 Runtime observation snapshots may be requested"
)
AUTH_BINDING_ID_IMMUTABLE = "Authorization binding identity cannot change"
CALLBACK_ADDR_UNAVAILABLE = "Callback address unavailable"
CALLBACK_CHALLENGE_RESP_LIMIT = "Callback challenge response exceeds limit"
CALLBACK_REQ_REJECTED = "Callback did not accept request"
CALLBACK_ADDR_UNSUPPORTED = "Callback DNS returned an unsupported address"
CALLBACK_REQ_LIMIT = "Callback request exceeds limit"
CALLBACK_DNS_REQUIRED = "Callback requires a DNS name"
CHANGE_LIMIT_RANGE_1_100 = "Change limit must be between 1 and 100"
CLAUDE_CRED_PATH_INVALID = (
    "Claude profile and Runtime key must be outside the working directory"
)
CODEX_NODE_LOOPBACK_REQUIRED = (
    "Codex pilot Node address must be a loopback host and port"
)
PG_PSYCOPG_URL_REQUIRED = (
    "Configure a PostgreSQL URL using the Psycopg 3 driver"
)
CONV_WAIT_RANGE_0_5 = (
    "Conversation wait must be greater than zero and at most five seconds"
)
SESSION_REQUIRED = "Current Runtime Session is required"
SESSION_UNAVAILABLE = "Current Runtime Session unavailable"
DB_PASSWORD_FILE_LIMIT = "Database password file exceeds its bound"
NODE_MODE_REQUIRED = "Desired mode is required"
GITHUB_REPO_ID_RANGE = (
    "GitHub repository ID must be a positive signed-64-bit integer"
)
GITHUB_REPO_FORMAT_INVALID = "github_repository must use owner/repository format"
HANDOFF_OUTCOME_REQUIRED = "Handoff outcome is required"
HISTORY_LIMIT_RANGE_1_100 = "History limit must be between 1 and 100"
ID_NOT_CANONICAL = "Identity is not canonical"
ENROLL_CONFIG_INCOMPLETE = "Incomplete native enrollment configuration"
NODE_COMM_CONFIG_INCOMPLETE = "Incomplete Node communication configuration"
NODE_PROOF_CONFIG_INCOMPLETE = "Incomplete Node proof configuration"
OBS_INCOMPLETE = "Incomplete observation"
CALLBACK_URL_INVALID = "Invalid callback URL"
CANDIDATE_INVALID = "Invalid candidate shape"
CONV_CURSOR_INVALID = "Invalid conversation cursor"
CONV_REVISION_INVALID = "Invalid conversation revision"
DB_PASSWORD_FILE_INVALID = "Invalid database password file"
DB_PORT_INVALID = "Invalid database port"
ED25519_SIGNATURE_LEN_INVALID = "Invalid Ed25519 signature length"
HOST_CONTEXT_REF_INVALID = "Invalid host context reference"
ID_INVALID = "Invalid identity"
NATIVE_CRED_INVALID = "Invalid native client credential"
ENROLL_BIND_INVALID = "Invalid native enrollment bind address"
ENROLL_CONFIG_FILE_SIZE_INVALID = "Invalid native enrollment configuration file size"
ENROLL_PORT_INVALID = "Invalid native enrollment port"
NODE_BIND_INVALID = "Invalid Node bind"
NODE_CONFIG_FILE_SIZE_INVALID = "Invalid Node configuration file size"
NODE_PORTS_INVALID = "Invalid Node listener ports"
NODE_SERVICE_CRED_INVALID = "Invalid Node service credential"
PROJECT_STATE_INVALID = "Invalid Project state"
GITHUB_APP_CONFIG_INVALID = "Invalid public GitHub App configuration"
REDIS_CRED_INVALID = "Invalid Redis credential"
SUSPENSION_TIME_INVALID = "Invalid suspended transition time"
TOKEN_INVALID = "Invalid token"
RUNTIME_CONFIG_INVALID = (
    "Lighthouse runtime configuration is missing or invalid"
)
LOGIN_EMPTY = "login must contain non-whitespace text"
MSG_TIME_REQUIRED = "Message creation timestamp is required"
PROOF_MISMATCH = "Mismatched proof"
COMM_PARTICIPANT_MISSING = "Missing communication Participant"
DB_TARGET_MISSING = "Missing database target"
PROOF_TIME_MISSING = "Missing proof time"
NAME_EMPTY = "name must contain non-whitespace text"
ENROLL_CONFIG_UNAVAILABLE = "Native enrollment configuration file is unavailable"
NODE_SESSION_MISMATCH = "Node did not establish the expected Runtime Session"
NODE_CHALLENGE_MISMATCH = "Node did not provide the selected Runtime challenge"
UUID_NOT_CANONICAL = "Noncanonical UUID"
OBS_STATE_SOURCE_REQUIRED = "Observation state/source are required"
PROJECT_ID_EXISTS = "Project local identity already exists"
RECEIPT_MILESTONE_REQUIRED = "Receipt milestone is required"
REPO_ACCOUNT_ID_EXISTS = "Repo Account identity already exists"
NODE_CONFIG_UNAVAILABLE = "Required Node configuration file is unavailable"
RUNTIME_KEY_TYPE_UNSUPPORTED = "Runtime key type is unsupported"
CRED_PATH_IN_CHECKOUT = "Store credentials outside the checkout"
DB_SETTINGS_CONFLICT = "Supply settings or a database URL, not both"
AUTH_WORKFLOW_INCOMPLETE = (
    "Supply the complete explicit authorization workflow graph"
)
TIMESTAMP_PRECISION_EXCEEDED = "Timestamp exceeds native precision"
RUNTIME_ID_LIMIT = "Too many Runtime identities"
PUBLIC_KEY_TYPE_INVALID = "Unexpected public key type"
DB_TARGET_UNSUPPORTED = "Unsupported database target"
RUNTIME_OP_UNSUPPORTED = "Unsupported Runtime operation"
CRED_OPERATOR_PATH_REQUIRED = (
    "Use an operator-only path for the protected credential"
)
DISPOSABLE_WORKSPACE_REQUIRED = (
    "Use a disposable workspace separate from credentials and checkout"
)
DPAPI_CRED_PATH_INVALID = (
    "Use the private Windows DPAPI credential file outside the checkout"
)
CLAUDE_DPAPI_RECOVERY_FAILED = (
    "Windows did not recover the protected Claude credential"
)


# LM Studio Runtime checkpoint and host boundary.
LM_RESPONSE_ID_MISSING = "LM Studio response identifier is unavailable"
LM_RESPONSE_ID_INVALID = "LM Studio response identifier is invalid"
LM_CHECKPOINT_PRIVATE = "LM Studio requires a private checkpoint location"
LM_CHECKPOINT_LOCK_UNSUPPORTED = "LM Studio checkpoint locking is unavailable on this host"
LM_CHECKPOINT_BUSY = "LM Studio checkpoint already has a writer"
LM_CHECKPOINT_ABSENT = "LM Studio checkpoint is absent; explicit initialization required"
LM_CHECKPOINT_EXISTS = "LM Studio checkpoint already exists; never initialize over it"
LM_CHECKPOINT_INVALID = "LM Studio checkpoint is invalid or bound to another Runtime or model"
LM_CONTEXT_UNCERTAIN = "LM Studio continuation is uncertain; preserve the checkpoint for Owner review"
LM_CONTEXT_ACTIVE = "LM Studio continuation is already uncertain"
LM_CHECKPOINT_NO_TURN = "LM Studio checkpoint has no active turn"
LM_CHECKPOINT_NO_MSG = "LM Studio checkpoint has no correlated Message"
LM_LOOPBACK_REQUIRED = "LM Studio URL must be an explicit loopback HTTP origin with a port"
LM_TOOLS_REQUIRED = "LM Studio requires exactly six approved Lighthouse tools"
LM_HTTP_FAILURE = "LM Studio Responses request failed (HTTP {status})"
LM_RESPONSE_LIMIT = "LM Studio response exceeded its size limit"
LM_RESPONSE_JSON = "LM Studio response was not valid JSON"
LM_RESPONSE_INCOMPLETE = "LM Studio did not complete the stored response"
LM_OUTPUT_UNSUPPORTED = "LM Studio returned an unsupported output item"
LM_CALL_INVALID = "LM Studio requested an invalid or repeated function call"
LM_ARGS_INVALID = "LM Studio function arguments are invalid"
LM_ARGS_SCHEMA = "LM Studio function arguments do not match the approved tool"
LM_READ_MISMATCH = "LM Studio READ does not match the active Message"
LM_CALL_LIMIT = "LM Studio turn exhausted its tool-call budget"
LM_RESPONSE_NOT_ADVANCED = "LM Studio did not advance the stored continuation"
LM_FINAL_MSG_MISSING = "LM Studio completed without a final model message"
LM_REOFFER_HELD = "LM Studio does not replay a prior delivery offer; Owner review required"
LM_KEY_TYPE = "LM Studio Runtime requires an Ed25519 private key"
LM_CONFIG_INVALID = "LM Studio Runtime configuration is invalid"
LM_RUNTIME_STOPPED = "LM Studio Runtime stopped; check Node readiness and preserve the checkpoint"
LM_RUNTIME_UNAVAILABLE = "LM Studio Runtime could not continue; preserve the checkpoint for review"
LM_CONFIRM_UNAVAILABLE = "LM Studio host confirmation was not confirmed; input will not be replayed"
LM_TOOL_RESULT_UNSUPPORTED = "Lighthouse tool returned an unsupported result"
LM_TOOL_RESULT_LIMIT = "Lighthouse tool result exceeded its size limit"
LM_TOOL_RESULT_JSON = "Lighthouse tool result was not valid JSON"
LM_TOOL_OUTCOME_UNKNOWN = "Lighthouse tool outcome could not be confirmed"
