"""Centralize human-readable Python failure text without changing error semantics.

Keep exception classes in their concept-owned modules. Machine-readable codes,
status enums and transport metadata remain owned by their existing contracts.
Messages describe failure conditions, never implementation task or PR identifiers.
Templates use named placeholders and accept only already-approved safe context;
never include credentials or raw provider/storage diagnostics.
"""

# CommunicationDeniedError
CURRENT_PROJECTROLE_DOES_NOT_PERMIT_THIS_OPERATION = "Current ProjectRole does not permit this operation"
DELIVERY_METADATA_DOES_NOT_PRESERVE_THE_PENDING_MESSAGE = (
    "Delivery metadata does not preserve the pending Message"
)
MESSAGE_EVIDENCE_IS_NO_LONGER_AVAILABLE = "Message evidence is no longer available"
MESSAGE_IS_NOT_ELIGIBLE_FOR_A_SAFE_RETRY = "Message is not eligible for a safe retry"
MESSAGE_IS_NO_LONGER_ELIGIBLE_FOR_AN_INITIAL_HANDOFF = "Message is no longer eligible for an initial handoff"
MESSAGE_SENDER_DOES_NOT_MATCH_CURRENT_AUTHORITY = "Message sender does not match current authority"
NEW_EVIDENCE_DOES_NOT_PRESERVE_THE_RETAINED_MESSAGE_MILESTONES = (
    "New evidence does not preserve the retained Message milestones"
)
OUTCOME_DESCRIBES_AN_EARLIER_OFFER = "Outcome describes an earlier offer"
OUTCOME_DOES_NOT_MATCH_THE_RUNTIME_S_RETAINED_HANDOFF = (
    "Outcome does not match the Runtime's retained handoff"
)
PENDING_MESSAGE_IS_NO_LONGER_AVAILABLE = "Pending Message is no longer available"
PROJECTROLE_DOES_NOT_PERMIT_READING_MESSAGES = "ProjectRole does not permit reading Messages"
PROJECT_IS_INACTIVE = "Project is inactive"
RECEIPT_DOES_NOT_MATCH_AN_AUTHORIZED_RECORDED_ATTEMPT = (
    "Receipt does not match an authorized recorded attempt"
)
REPLACEMENT_RUNTIME_IS_NOT_ENABLED = "Replacement Runtime is not enabled"
RUNTIME_AUTHORITY_CHANGED = "Runtime authority changed"
RUNTIME_IS_NOT_ENABLED = "Runtime is not enabled"
SUPPLY_ONE_AUTHENTICATED_AUTHORITY = "Supply one authenticated authority"

# CommunicationNotFoundError
OWNER_INBOX_MESSAGE_DOES_NOT_EXIST = "Owner inbox Message does not exist"
PROJECT_DOES_NOT_EXIST = "Project does not exist"
RECIPIENT_ROLE_DOES_NOT_BELONG_TO_THIS_PROJECT = "Recipient role does not belong to this Project"
REPLY_TARGET_IS_NOT_VISIBLE_IN_THIS_PROJECT = "Reply target is not visible in this Project"
ROLEASSIGNMENT_DOES_NOT_EXIST = "RoleAssignment does not exist"
ROLE_OR_RUNTIME_DOES_NOT_EXIST = "Role or Runtime does not exist"
SENT_MESSAGE_DOES_NOT_EXIST = "Sent Message does not exist"
SENT_MESSAGE_IS_NOT_VISIBLE_TO_THIS_ROLE = "Sent Message is not visible to this role"

# ConversationResetRequiredError
CONVERSATION_REVISION_IS_BEYOND_RETAINED_HISTORY = "Conversation revision is beyond retained history"
CONVERSATION_VIEW_CHANGED_REPLAY_FROM_AN_EMPTY_CURSOR = (
    "Conversation view changed; replay from an empty cursor"
)

# CredentialDownloadUnavailableError
CREDENTIAL_IS_NO_LONGER_CURRENT = "credential is no longer current"
NATIVE_DOWNLOAD_IS_UNAVAILABLE_REPLACE_THE_CREDENTIAL = (
    "native download is unavailable; replace the credential"
)
PENDING_NATIVE_DOWNLOADS_ARE_FULL_REPLACE_WHEN_A_SLOT_IS_FREE = (
    "pending native downloads are full; replace when a slot is free"
)

# GitHub / protected credentials — CredentialError
CREDENTIAL_ROTATION_RETENTION_FAILED = "Rotated credential retention failed"
PROTECTED_CREDENTIAL_CONFIGURATION_IS_UNAVAILABLE = "Protected credential configuration is unavailable"
PROTECTED_CREDENTIAL_DELETION_COULD_NOT_BE_CONFIRMED = "Protected credential deletion could not be confirmed"
PROTECTED_CREDENTIAL_READ_FAILED = "Protected credential read failed"
PROTECTED_CREDENTIAL_REFERENCE_IS_INVALID = "Protected credential reference is invalid"
PROTECTED_CREDENTIAL_RETENTION_COULD_NOT_BE_CONFIRMED = (
    "Protected credential retention could not be confirmed"
)
PROTECTED_CREDENTIAL_VALUE_IS_INVALID = "Protected credential value is invalid"
PROTECTED_CREDENTIAL_WRITE_COULD_NOT_BE_CONFIRMED = "Protected credential write could not be confirmed"

# DeliveryUnavailableError
CONVERSATION_NOTIFICATION_UNAVAILABLE = "Conversation notification unavailable"
CONVERSATION_SUBSCRIPTION_UNAVAILABLE = "Conversation subscription unavailable"
CONVERSATION_WAKE_UPS_ARE_NOT_CONFIGURED = "Conversation wake-ups are not configured"
HOST_BUSY_BEFORE_ACCEPTING_ITS_FIRST_OFFER = "Host busy before accepting its first offer"
MESSAGE_HINT_QUEUE_IS_UNAVAILABLE = "Message hint queue is unavailable"

# Dot subscription errors
A_DIFFERENT_DOT_CALLBACK_IS_ALREADY_ACTIVE = "A different Dot callback is already active"
DOT_CALLBACK_CHALLENGE_COULD_NOT_BE_VERIFIED = "Dot callback challenge could not be verified"
INVALID_DOT_CALLBACK_CREDENTIALS = "Invalid Dot callback credentials"
UNSUPPORTED_DOT_SUBSCRIPTION = "Unsupported Dot subscription"

# HTTPException
BACKEND_DATABASE_IS_NOT_READY = "Backend database is not ready"
PROTECTED_CREDENTIAL_CAPABILITY_IS_UNAVAILABLE = "Protected credential capability is unavailable"

# LocalInstallationAssociationError
THE_LOCAL_NODE_MUST_REFERENCE_THE_LOCAL_MACHINE = "the local Node must reference the local Machine"

# LookupError
REPO_ACCOUNT_DOES_NOT_EXIST = "Repo Account does not exist"

# MessageConflictError
MESSAGE_UID_ALREADY_IDENTIFIES_A_DIFFERENT_MESSAGE = "Message UID already identifies a different Message"
MESSAGE_UID_ALREADY_IDENTIFIES_DIFFERENT_CONTENT = "Message UID already identifies different content"

# MessageInvariantError
ASSIGNMENT_TIMESTAMPS_MUST_BE_TIMEZONE_AWARE_UTC = "Assignment timestamps must be timezone-aware UTC"
COMMUNICATION_TIMESTAMPS_MUST_BE_TIMEZONE_AWARE_UTC = "Communication timestamps must be timezone-aware UTC"
DELIVERY_CANNOT_PREDATE_NODE_ACCEPTANCE = "Delivery cannot predate Node acceptance"
ENVELOPE_FIELDS_CANNOT_BE_DELETED = "Envelope fields cannot be deleted"
ENVELOPE_STATUS_AND_MILESTONE_TIMESTAMPS_DISAGREE = "Envelope status and milestone timestamps disagree"
HOST_EVIDENCE_DOES_NOT_CORRELATE_TO_THIS_OFFERED_MESSAGE = (
    "Host evidence does not correlate to this offered Message"
)
OWNER_TO_OWNER_PROJECT_MESSAGING_IS_UNSUPPORTED = "Owner-to-Owner Project messaging is unsupported"
PARTICIPANT_MUST_IDENTIFY_OWNER_OR_ONE_PROJECTROLE = "Participant must identify Owner or one ProjectRole"
READ_CANNOT_PREDATE_ESTABLISHED_DELIVERY = "Read cannot predate established delivery"
RECEIPT_CANNOT_PREDATE_NODE_ACCEPTANCE = "Receipt cannot predate Node acceptance"
ROLE_RELEASE_CANNOT_PREDATE_ASSIGNMENT = "Role release cannot predate assignment"
USE_ENVELOPE_MILESTONE_METHODS_ITS_MESSAGE_IS_FIXED = "Use Envelope milestone methods; its Message is fixed"

# NodeUnavailableError
CHALLENGE_COULD_NOT_BE_STORED = "Challenge could not be stored"
LOCAL_NODE_IDENTITY_CHANGED_RECONCILE_STARTUP = "local Node identity changed; reconcile startup"
LOCAL_NODE_IDENTITY_UNAVAILABLE = "Local Node identity is unavailable"
LOCAL_NODE_INITIALIZATION_IS_REQUIRED = "Local Node initialization is required"
LOCAL_NODE_MUST_BE_INITIALIZED_BEFORE_STARTUP = "Local Node must be initialized before startup"
NODE_AUTHORITY_CLEARING_COULD_NOT_BE_CONFIRMED = "Node authority clearing could not be confirmed"
NODE_HTTP_LISTENER_DID_NOT_START = "Node HTTP listener did not start"
NODE_IS_NOT_READY_FOR_RUNTIME_OPERATIONS = "Node is not ready for Runtime operations"
NODE_PROOF_QUERY_IS_UNAVAILABLE = "Node proof query is unavailable"
NODE_RETURNED_MISMATCHED_EVIDENCE = "Node returned mismatched evidence"
NODE_STARTUP_RECONCILIATION_COULD_NOT_BE_CONFIRMED = "Node startup reconciliation could not be confirmed"
POSTGRESQL_AUTHORITY_IS_UNAVAILABLE = "PostgreSQL authority is unavailable"
POSTGRESQL_PROOF_EVIDENCE_IS_UNAVAILABLE = "PostgreSQL proof evidence is unavailable"
REDIS_CHALLENGE_STATE_IS_INVALID = "Redis challenge state is invalid"
REDIS_PRESENCE_RECONCILIATION_FAILED = "Redis presence reconciliation failed"
REDIS_PRESENCE_UNAVAILABLE = "Redis presence unavailable"
REDIS_SESSION_STATE_IS_INVALID = "Redis Session state is invalid"
RUNTIME_AUTHORITY_LOCAL_NODE_IDENTITY_UNAVAILABLE = "local Node identity is unavailable"
RUNTIME_POSSESSION_COMMIT_COULD_NOT_BE_CONFIRMED = "Runtime possession commit could not be confirmed"
RUNTIME_SIGNATURE_VERIFICATION_IS_UNAVAILABLE = "Runtime signature verification is unavailable"
SUSPENDED_RUNTIME_CLEANUP_IS_NOT_CONFIGURED = "Suspended Runtime cleanup is not configured"

# NotImplementedError
DELIVERY_QUEUE_NOT_CONFIGURED = "Message delivery queue is not configured"

# ObservationInvariantError
OBSERVATION_REQUIRES_TIMEZONE_AWARE_UTC = "Observation requires timezone-aware UTC"

# ObservationUnavailableError
RUNTIME_OBSERVATION_COULD_NOT_BE_STORED = "Runtime observation could not be stored"
RUNTIME_OBSERVATION_IS_UNVERIFIABLE = "Runtime observation is unverifiable"

# PersistenceError
PERSISTENCE_COULD_NOT_BE_CONFIRMED = "Persistence could not be confirmed"

# RegistryConflictError
CREDENTIAL_CHANGED_REFRESH_THE_SUMMARY = "credential changed; refresh the summary"
CURRENT_CREDENTIAL_CANNOT_ESTABLISH_AUTHORITY = "current credential cannot establish authority"
INITIALIZE_THE_LOCAL_INSTALLATION_FIRST = "initialize the local installation first"
LIFECYCLE_TRANSITION_REQUIRES_TIMEZONE_AWARE_UTC = "Lifecycle transition requires timezone-aware UTC"
LIFECYCLE_TRANSITION_CLOCK_MUST_ADVANCE = (
    "Lifecycle transition timestamp must advance; retry after the clock advances"
)
LOCAL_INSTALLATION_ALREADY_EXISTS = "local installation already exists"
NODE_MODE_AUDIT_IS_NOT_CONFIGURED = "Node mode audit is not configured"
PROJECTROLE_IDENTITY_IS_ALREADY_PRESENT = "ProjectRole identity is already present"
PROJECT_LIFECYCLE_AUDIT_IS_NOT_CONFIGURED = "Project lifecycle audit is not configured"
PUBLIC_CREDENTIAL_FACTS_ARE_IMMUTABLE = "public credential facts are immutable"
REGISTRY_IDENTITY_ALREADY_EXISTS = "registry identity already exists"
REPLACEMENT_RUNTIME_ALREADY_HAS_AN_OPEN_ASSIGNMENT = "Replacement Runtime already has an open assignment"
RETIRED_RUNTIME_CANNOT_RECEIVE_CREDENTIALS = "retired Runtime cannot receive credentials"
RETIRED_RUNTIME_LIFECYCLE_IS_TERMINAL = "Retired Runtime lifecycle is terminal"
ROLEASSIGNMENT_CHANGED_REFRESH_BEFORE_REPLACING = "RoleAssignment changed; refresh before replacing"
ROLEASSIGNMENT_IS_NO_LONGER_OPEN = "RoleAssignment is no longer open"
ROLE_OR_RUNTIME_ALREADY_HAS_AN_OPEN_ASSIGNMENT = "Role or Runtime already has an open assignment"
RUNTIME_ASSOCIATIONS_ARE_IMMUTABLE = "Runtime associations are immutable"
RUNTIME_CHANGED_DURING_REACTIVATION_REFRESH = "Runtime changed during reactivation; refresh"
RUNTIME_RETIREMENT_PARTICIPATION_IS_NOT_CONFIGURED = "Runtime retirement participation is not configured"
RUNTIME_SUSPENDED_TRANSITION_CHANGED = "Runtime suspended transition changed"
SAVED_CREDENTIAL_IS_NO_LONGER_CURRENT = "saved credential is no longer current"

# RegistryNotFoundError
AGENT_DOES_NOT_EXIST = "Agent does not exist"
CREDENTIAL_DOES_NOT_EXIST = "credential does not exist"
NODE_DOES_NOT_EXIST = "Node does not exist"
RUNTIME_DOES_NOT_BELONG_TO_THE_LOCAL_NODE = "Runtime does not belong to the local Node"
RUNTIME_DOES_NOT_EXIST = "Runtime does not exist"

# RuntimeAccessDeniedError
AUTHENTICATION_CHALLENGE_EXPIRED = "authentication challenge expired"
AUTHENTICATION_CHALLENGE_IS_UNAVAILABLE = "authentication challenge is unavailable"
CREDENTIAL_CHANGED_DURING_AUTHENTICATION = "credential changed during authentication"
NEW_RUNTIME_AUTHENTICATION_IS_SUSPENDED = "new Runtime authentication is suspended"
RUNTIME_CREDENTIAL_OR_PARTICIPATION_IS_NOT_CURRENT = "Runtime credential or participation is not current"
RUNTIME_PROOF_COULD_NOT_BE_VERIFIED = "Runtime proof could not be verified"
RUNTIME_SESSION_CANNOT_BE_RENEWED = "Runtime Session cannot be renewed"
RUNTIME_SESSION_CHANGED_BEFORE_OBSERVATION_STORAGE = "Runtime Session changed before observation storage"
RUNTIME_SESSION_CHANGED_DURING_ACCESS_ADMISSION = "Runtime Session changed during access admission"
RUNTIME_SESSION_IS_EXPIRED_OR_UNAVAILABLE = "Runtime Session is expired or unavailable"
RUNTIME_SESSION_IS_NO_LONGER_CURRENT = "Runtime Session is no longer current"

# RuntimeError
AN_UNMANAGED_DATABASE_TRANSACTION_ALREADY_EXISTS = "An unmanaged database transaction already exists"
A_NESTED_FAILURE_REQUIRES_TRANSACTION_ROLLBACK = "A nested failure requires transaction rollback"
A_WRITE_SCOPE_CANNOT_JOIN_A_READ_ONLY_TRANSACTION = "A write scope cannot join a read-only transaction"
CLAUDE_BOOTSTRAP_DID_NOT_SUCCEED = "Claude bootstrap did not succeed"
CLAUDE_DID_NOT_RETURN_A_TERMINAL_RESULT = "Claude did not return a terminal result"
CLAUDE_SDK_OPERATION_ENDED_WITHOUT_A_REUSABLE_CONTEXT = (
    "Claude SDK operation ended without a reusable context"
)
DEDICATED_CLAUDE_CONTEXT_COULD_NOT_BE_VERIFIED = "Dedicated Claude context could not be verified"
REPOSITORY_ACCESS_REQUIRES_AN_EXPLICIT_TRANSACTION = "Repository access requires an explicit transaction"
TRANSACTION_CAPABILITY_CANNOT_CROSS_WORKERS = "Transaction capability cannot cross workers"

# RuntimeKeyGenerationError
RUNTIME_KEY_GENERATION_UNAVAILABLE = "Runtime key generation unavailable"

# SystemExit
CLAUDE_RUNTIME_STOPPED = (
    "Claude Runtime stopped; check the private profile, SDK setup, and verified Node authority"
)
CODEX_RUNTIME_STOPPED_AT_NODE_RPC = "Codex Runtime stopped at Node RPC: {status}"
CODEX_RUNTIME_STOPPED_CHECK_LOCAL_PROVISIONING_AND_VERIFIED_TLS = (
    "Codex Runtime stopped: check local provisioning and verified TLS"
)
CODEX_RUNTIME_STOPPED = "Codex Runtime stopped: {reason}"
DOT_RUNTIME_STOPPED = (
    "Dot Runtime stopped: local startup or Node participation could not be confirmed"
)
LIGHTHOUSE_NODE_STARTUP_FAILED = (
    "Lighthouse Node could not start: check private configuration, schema, Redis and listeners"
)
LIGHTHOUSE_STDIO_BRIDGE_COULD_NOT_ESTABLISH_RUNTIME_AUTHORITY = (
    "Lighthouse stdio bridge could not establish Runtime authority"
)

# TimeoutError
CALLBACK_DEADLINE_ELAPSED = "Callback deadline elapsed"

# Transport errors
NODE_CONVERSATION_WATCH_UNAVAILABLE = "Node conversation watch is unavailable"
ANOTHER_CONVERSATION_WATCH_IS_ALREADY_ACTIVE = "Another conversation watch is already active"
BACKEND_SERVICE_AUTHENTICATION_REQUIRED = "Backend service authentication required"
COMMUNICATION_COULD_NOT_BE_CONFIRMED = "Communication could not be confirmed"
COMMUNICATION_IS_NOT_AUTHORIZED = "Communication is not authorized"
COMMUNICATION_OUTCOME_COULD_NOT_BE_CONFIRMED = "Communication outcome could not be confirmed"
COMMUNICATION_REQUEST_IS_INVALID_OR_NOT_AUTHORIZED = "Communication request is invalid or not authorized"
COMMUNICATION_TOOL_REQUEST_IS_INVALID_OR_TOO_LARGE = "Communication tool request is invalid or too large"
CURRENT_BACKEND_AUTHORITY_IS_REQUIRED = "Current Backend authority is required"
CURRENT_COMMUNICATION_AUTHORITY_IS_REQUIRED = "Current communication authority is required"
CURRENT_PARTICIPATION_DOES_NOT_AUTHORIZE_THIS_OPERATION = (
    "Current participation does not authorize this operation"
)
CURRENT_RUNTIME_AUTHORITY_COULD_NOT_BE_ESTABLISHED = "Current Runtime authority could not be established"
CURRENT_RUNTIME_AUTHORITY_IS_REQUIRED = "Current Runtime authority is required"
DEDICATED_CLAUDE_CONTEXT_IS_NOT_VERIFIED = "Dedicated Claude context is not verified"
DESKTOP_REQUEST_COULD_NOT_BE_COMPLETED = "Desktop request could not be completed"
DOT_SUBSCRIPTION_IS_NOT_ACTIVE = "Dot subscription is not active"
HISTORY_EXCEEDS_THE_RESPONSE_LIMIT_REQUEST_FEWER_RECORDS = (
    "History exceeds the response limit; request fewer records"
)
INVALID_COMMUNICATION_ARGUMENTS = "Invalid communication arguments"
INVALID_COMMUNICATION_REQUEST = "Invalid communication request"
INVALID_ENROLLMENT_INPUT = "Invalid enrollment input"
INVALID_NODE_ADMINISTRATION_INPUT = "Invalid Node administration input"
MALFORMED_NODE_REQUEST = "Malformed Node request"
MESSAGE_UID_IDENTIFIES_A_DIFFERENT_MESSAGE = "Message UID identifies a different Message"
NATIVE_CLIENT_AUTHENTICATION_IS_REQUIRED = "Native client authentication is required"
NATIVE_ENROLLMENT_OPERATION_FAILED = "Native enrollment operation failed"
NODE_ADMINISTRATION_DEADLINE_ELAPSED = "Node administration deadline elapsed"
NODE_ADMINISTRATION_IS_NOT_CONFIGURED = "Node administration is not configured"
NODE_ADMINISTRATION_OUTCOME_IS_UNCONFIRMED = "Node administration outcome is unconfirmed"
NODE_AUTHORITY_IS_UNAVAILABLE = "Node authority is unavailable"
NODE_COMMUNICATIONS_ARE_NOT_CONFIGURED = "Node communications are not configured"
NODE_COMMUNICATION_OUTCOME_COULD_NOT_BE_CONFIRMED = "Node communication outcome could not be confirmed"
NODE_REQUEST_DEADLINE_HAS_ELAPSED = "Node request deadline has elapsed"
PARTICIPATION_IS_NOT_AUTHORIZED = "Participation is not authorized"
PRIVATE_DOT_TRANSPORT_REQUIRED = "Private Dot transport required"
REFRESH_NODE_STATUS_BEFORE_CHANGING_MODE = "Refresh Node status before changing mode"
REFRESH_REGISTRY_STATE_BEFORE_DECIDING_WHETHER_TO_REPLACE = (
    "Refresh registry state before deciding whether to replace"
)
REGISTERED_LOCAL_IDENTITY_NOT_FOUND = "Registered local identity not found"
REGISTRY_IDENTITY_NOT_FOUND = "Registry identity not found"
REGISTRY_WRITE_OR_READ_COULD_NOT_BE_CONFIRMED = "Registry write or read could not be confirmed"
REQUESTED_COMMUNICATION_IS_NOT_AVAILABLE = "Requested communication is not available"
RESPONSE_EXCEEDS_THE_LIMIT_REQUEST_FEWER_RECORDS = "Response exceeds the limit; request fewer records"
RUNTIME_KEY_GENERATION_IS_UNAVAILABLE = "Runtime key generation is unavailable"
RUNTIME_OBSERVATION_IS_UNAVAILABLE = "Runtime observation is unavailable"
WATCH_DEADLINE_ELAPSED = "Watch deadline elapsed"

# TypeError
PROJECT_MUST_BE_A_PROJECTCREATE = "project must be a ProjectCreate"
PROJECT_MUST_BE_A_PROJECTUPDATE = "project must be a ProjectUpdate"
PROVIDE_EITHER_PROJECTCREATE_OR_INDIVIDUAL_FIELDS = "provide either ProjectCreate or individual fields"
STATE_MUST_BE_A_PROJECTSTATE_OR_NONE = "state must be a ProjectState or None"

# ValueError
AMBIGUOUS_DATABASE_SOURCE = "Ambiguous database source"
AN_ED25519_RUNTIME_KEY_IS_REQUIRED = "An Ed25519 Runtime key is required"
AT_MOST_100_RUNTIME_OBSERVATION_SNAPSHOTS_MAY_BE_REQUESTED = (
    "At most 100 Runtime observation snapshots may be requested"
)
AUTHORIZATION_BINDING_IDENTITY_CANNOT_CHANGE = "Authorization binding identity cannot change"
CALLBACK_ADDRESS_UNAVAILABLE = "Callback address unavailable"
CALLBACK_CHALLENGE_RESPONSE_EXCEEDS_LIMIT = "Callback challenge response exceeds limit"
CALLBACK_DID_NOT_ACCEPT_REQUEST = "Callback did not accept request"
CALLBACK_DNS_RETURNED_AN_UNSUPPORTED_ADDRESS = "Callback DNS returned an unsupported address"
CALLBACK_REQUEST_EXCEEDS_LIMIT = "Callback request exceeds limit"
CALLBACK_REQUIRES_A_DNS_NAME = "Callback requires a DNS name"
CHANGE_LIMIT_MUST_BE_BETWEEN_1_AND_100 = "Change limit must be between 1 and 100"
CLAUDE_PROFILE_AND_RUNTIME_KEY_MUST_BE_OUTSIDE_THE_WORKING_DIRECTORY = (
    "Claude profile and Runtime key must be outside the working directory"
)
CODEX_PILOT_NODE_ADDRESS_MUST_BE_A_LOOPBACK_HOST_AND_PORT = (
    "Codex pilot Node address must be a loopback host and port"
)
CONFIGURE_A_POSTGRESQL_URL_USING_THE_PSYCOPG_3_DRIVER = (
    "Configure a PostgreSQL URL using the Psycopg 3 driver"
)
CONVERSATION_WAIT_MUST_BE_GREATER_THAN_ZERO_AND_AT_MOST_FIVE_SECONDS = (
    "Conversation wait must be greater than zero and at most five seconds"
)
CURRENT_RUNTIME_SESSION_IS_REQUIRED = "Current Runtime Session is required"
CURRENT_RUNTIME_SESSION_UNAVAILABLE = "Current Runtime Session unavailable"
DATABASE_PASSWORD_FILE_EXCEEDS_ITS_BOUND = "Database password file exceeds its bound"
DESIRED_MODE_IS_REQUIRED = "Desired mode is required"
GITHUB_REPOSITORY_ID_MUST_BE_A_POSITIVE_SIGNED_64_BIT_INTEGER = (
    "GitHub repository ID must be a positive signed-64-bit integer"
)
GITHUB_REPOSITORY_MUST_USE_OWNER_REPOSITORY_FORMAT = "github_repository must use owner/repository format"
HANDOFF_OUTCOME_IS_REQUIRED = "Handoff outcome is required"
HISTORY_LIMIT_MUST_BE_BETWEEN_1_AND_100 = "History limit must be between 1 and 100"
IDENTITY_IS_NOT_CANONICAL = "Identity is not canonical"
INCOMPLETE_NATIVE_ENROLLMENT_CONFIGURATION = "Incomplete native enrollment configuration"
INCOMPLETE_NODE_COMMUNICATION_CONFIGURATION = "Incomplete Node communication configuration"
INCOMPLETE_NODE_PROOF_CONFIGURATION = "Incomplete Node proof configuration"
INCOMPLETE_OBSERVATION = "Incomplete observation"
INVALID_CALLBACK_URL = "Invalid callback URL"
INVALID_CANDIDATE_SHAPE = "Invalid candidate shape"
INVALID_CONVERSATION_CURSOR = "Invalid conversation cursor"
INVALID_CONVERSATION_REVISION = "Invalid conversation revision"
INVALID_DATABASE_PASSWORD_FILE = "Invalid database password file"
INVALID_DATABASE_PORT = "Invalid database port"
INVALID_ED25519_SIGNATURE_LENGTH = "Invalid Ed25519 signature length"
INVALID_HOST_CONTEXT_REFERENCE = "Invalid host context reference"
INVALID_IDENTITY = "Invalid identity"
INVALID_NATIVE_CLIENT_CREDENTIAL = "Invalid native client credential"
INVALID_NATIVE_ENROLLMENT_BIND_ADDRESS = "Invalid native enrollment bind address"
INVALID_NATIVE_ENROLLMENT_CONFIGURATION_FILE_SIZE = "Invalid native enrollment configuration file size"
INVALID_NATIVE_ENROLLMENT_PORT = "Invalid native enrollment port"
INVALID_NODE_BIND = "Invalid Node bind"
INVALID_NODE_CONFIGURATION_FILE_SIZE = "Invalid Node configuration file size"
INVALID_NODE_LISTENER_PORTS = "Invalid Node listener ports"
INVALID_NODE_SERVICE_CREDENTIAL = "Invalid Node service credential"
INVALID_PROJECT_STATE = "Invalid Project state"
INVALID_PUBLIC_GITHUB_APP_CONFIGURATION = "Invalid public GitHub App configuration"
INVALID_REDIS_CREDENTIAL = "Invalid Redis credential"
INVALID_SUSPENDED_TRANSITION_TIME = "Invalid suspended transition time"
INVALID_TOKEN = "Invalid token"
LIGHTHOUSE_RUNTIME_CONFIGURATION_IS_MISSING_OR_INVALID = (
    "Lighthouse runtime configuration is missing or invalid"
)
LOGIN_MUST_CONTAIN_NON_WHITESPACE_TEXT = "login must contain non-whitespace text"
MESSAGE_CREATION_TIMESTAMP_IS_REQUIRED = "Message creation timestamp is required"
MISMATCHED_PROOF = "Mismatched proof"
MISSING_COMMUNICATION_PARTICIPANT = "Missing communication Participant"
MISSING_DATABASE_TARGET = "Missing database target"
MISSING_PROOF_TIME = "Missing proof time"
NAME_MUST_CONTAIN_NON_WHITESPACE_TEXT = "name must contain non-whitespace text"
NATIVE_ENROLLMENT_CONFIGURATION_FILE_IS_UNAVAILABLE = "Native enrollment configuration file is unavailable"
NODE_DID_NOT_ESTABLISH_THE_EXPECTED_RUNTIME_SESSION = "Node did not establish the expected Runtime Session"
NODE_DID_NOT_PROVIDE_THE_SELECTED_RUNTIME_CHALLENGE = "Node did not provide the selected Runtime challenge"
NONCANONICAL_UUID = "Noncanonical UUID"
OBSERVATION_STATE_SOURCE_ARE_REQUIRED = "Observation state/source are required"
PROJECT_LOCAL_IDENTITY_ALREADY_EXISTS = "Project local identity already exists"
RECEIPT_MILESTONE_IS_REQUIRED = "Receipt milestone is required"
RECOVERY_BATCH_MUST_CONTAIN_1_100_RECORDS = "Recovery batch must contain 1..100 records"
REPO_ACCOUNT_IDENTITY_ALREADY_EXISTS = "Repo Account identity already exists"
REQUIRED_NODE_CONFIGURATION_FILE_IS_UNAVAILABLE = "Required Node configuration file is unavailable"
RUNTIME_KEY_TYPE_IS_UNSUPPORTED = "Runtime key type is unsupported"
STORE_CREDENTIALS_OUTSIDE_THE_CHECKOUT = "Store credentials outside the checkout"
SUPPLY_SETTINGS_OR_A_DATABASE_URL_NOT_BOTH = "Supply settings or a database URL, not both"
SUPPLY_THE_COMPLETE_EXPLICIT_AUTHORIZATION_WORKFLOW_GRAPH = (
    "Supply the complete explicit authorization workflow graph"
)
TIMESTAMP_EXCEEDS_NATIVE_PRECISION = "Timestamp exceeds native precision"
TOO_MANY_RUNTIME_IDENTITIES = "Too many Runtime identities"
UNEXPECTED_PUBLIC_KEY_TYPE = "Unexpected public key type"
UNSUPPORTED_DATABASE_TARGET = "Unsupported database target"
UNSUPPORTED_RUNTIME_OPERATION = "Unsupported Runtime operation"
USE_AN_OPERATOR_ONLY_PATH_FOR_THE_PROTECTED_CREDENTIAL = (
    "Use an operator-only path for the protected credential"
)
USE_A_DISPOSABLE_WORKSPACE_SEPARATE_FROM_CREDENTIALS_AND_CHECKOUT = (
    "Use a disposable workspace separate from credentials and checkout"
)
USE_THE_PRIVATE_WINDOWS_DPAPI_CREDENTIAL_FILE_OUTSIDE_THE_CHECKOUT = (
    "Use the private Windows DPAPI credential file outside the checkout"
)
WINDOWS_DID_NOT_RECOVER_THE_PROTECTED_CLAUDE_CREDENTIAL = (
    "Windows did not recover the protected Claude credential"
)
