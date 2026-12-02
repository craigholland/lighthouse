/*! Explicit first enrollment and private paper-authorized recovery. */
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{fs, io::Read, path::PathBuf};
use subtle::ConstantTimeEq;
use time::{Duration, OffsetDateTime};
use uuid::Uuid;
use zeroize::Zeroizing;

use super::operator_inventory::TrustInventory;
use super::{
    operator_client::{DatabaseStamp, Mode, OperatorClient, Scope},
    operator_host::{ControlDirectory, PrivateConsole},
    operator_webauthn,
    owner_trust::HostError,
    owner_webauthn::assert_with_hello,
};

#[derive(Debug)]
pub(super) enum WorkflowError {
    Console,
    Invalid,
    Held,
}

impl From<HostError> for WorkflowError {
    fn from(value: HostError) -> Self {
        match value {
            HostError::PrivateConsole => Self::Console,
            HostError::ProtectedStorage => Self::Held,
        }
    }
}

impl WorkflowError {
    pub fn public_message(&self) -> &'static str {
        match self {
            Self::Console => "A private elevated Windows console with no redirected handles is required.",
            Self::Invalid => "Input was declined or did not match the selected operation.",
            Self::Held => "The operation was not confirmed. Do not retry the write or delete a candidate credential.",
        }
    }
}

#[derive(Clone, Copy, Eq, PartialEq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
enum RecordMode {
    Ready,
    RecoveryRequired,
    BootstrapPending,
    RecoveryPending,
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Control {
    version: u8,
    installation_uid: Uuid,
    owner_uid: Uuid,
    authority_epoch: u64,
    initialized: bool,
    recovery_code_uid: Option<Uuid>,
    recovery_code_verifier: Option<String>,
    database: ControlDatabase,
    mode: RecordMode,
    pending_operation_uid: Option<Uuid>,
    pending_authority_epoch: Option<u64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    restore_intent_uid: Option<Uuid>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    capability: Option<Capability>,
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct ControlDatabase {
    system_identifier: u64,
    database_oid: u32,
}

#[derive(Clone, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Capability {
    verifier: String,
    expires_at: String,
}

impl Control {
    fn checked(bytes: &[u8]) -> Result<Self, WorkflowError> {
        let state: Self = serde_json::from_slice(bytes).map_err(|_| WorkflowError::Held)?;
        if state.version != 1
            || state.installation_uid.is_nil()
            || state.owner_uid.is_nil()
            || state.authority_epoch == 0
            || state.authority_epoch >= i64::MAX as u64
            || !state.initialized
            || state.recovery_code_uid.is_none_or(|uid| uid.is_nil())
            || state
                .recovery_code_verifier
                .as_deref()
                .and_then(from_hex::<32>)
                .is_none()
            || state.database.system_identifier == 0
            || state.database.database_oid == 0
            || !matches!(state.mode, RecordMode::Ready | RecordMode::RecoveryRequired)
            || state.pending_operation_uid.is_some()
            || state.pending_authority_epoch.is_some()
            || state.capability.is_some()
            || state
                .restore_intent_uid
                .is_some_and(|uid| uid.is_nil() || state.mode == RecordMode::Ready)
        {
            return Err(WorkflowError::Held);
        }
        Ok(state)
    }

    fn scope(&self, mode: Mode) -> Result<Scope, WorkflowError> {
        Ok(Scope {
            operation_uid: self.pending_operation_uid.ok_or(WorkflowError::Held)?,
            installation_uid: self.installation_uid,
            owner_uid: self.owner_uid,
            mode,
            prior_epoch: self.authority_epoch,
            next_epoch: self.pending_authority_epoch.ok_or(WorkflowError::Held)?,
            database: DatabaseStamp {
                system_identifier: self.database.system_identifier.to_string(),
                database_oid: self.database.database_oid,
            },
        })
    }

    fn start(&mut self, mode: Mode, uid: Uuid, capability: &[u8; 32]) -> Result<(), WorkflowError> {
        self.pending_operation_uid = Some(uid);
        self.pending_authority_epoch = Some(match mode {
            Mode::BootstrapPending => self.authority_epoch,
            Mode::RecoveryPending => self
                .authority_epoch
                .checked_add(1)
                .filter(|epoch| *epoch <= i64::MAX as u64)
                .ok_or(WorkflowError::Held)?,
        });
        self.mode = match mode {
            Mode::BootstrapPending => RecordMode::BootstrapPending,
            Mode::RecoveryPending => RecordMode::RecoveryPending,
        };
        self.capability = Some(Capability {
            verifier: digest_hex(capability),
            expires_at: expiry()?,
        });
        Ok(())
    }

    fn save(&self, host: &ControlDirectory, replace: bool) -> Result<(), WorkflowError> {
        let bytes = serde_json::to_vec(self).map_err(|_| WorkflowError::Held)?;
        host.write_control(&bytes, replace).map_err(Into::into)
    }

    fn ready(&mut self, epoch: u64, uid: Uuid, paper: &[u8; 32]) {
        self.mode = RecordMode::Ready;
        self.initialized = true;
        self.authority_epoch = epoch;
        self.recovery_code_uid = Some(uid);
        self.recovery_code_verifier = Some(digest_hex(paper));
        self.pending_operation_uid = None;
        self.pending_authority_epoch = None;
        self.restore_intent_uid = None;
        self.capability = None;
    }
}

pub(super) fn operate() -> Result<(), WorkflowError> {
    let console = PrivateConsole::open()?;
    let action = console.read(
        "Lighthouse private operator. Enter PROVISION-TRUST, BOOTSTRAP, RECOVER, CONFIRM-ENROLLMENT, RETIRE-ENROLLMENT or PREPARE-RESTORE: ",
        false,
    )?;
    match action.as_str() {
        "PROVISION-TRUST" => provision(&console),
        "BOOTSTRAP" => enroll(&console, Mode::BootstrapPending),
        "RECOVER" => enroll(&console, Mode::RecoveryPending),
        "CONFIRM-ENROLLMENT" => confirm_enrollment(&console),
        "RETIRE-ENROLLMENT" => retire_enrollment(&console),
        "PREPARE-RESTORE" => prepare_restore(&console),
        _ => Err(WorkflowError::Invalid),
    }
}

fn provision(console: &PrivateConsole) -> Result<(), WorkflowError> {
    let path = PathBuf::from(
        console
            .read(
                "Absolute path to the public backend CA certificate: ",
                false,
            )?
            .as_str(),
    );
    if !path.is_absolute() {
        return Err(WorkflowError::Invalid);
    }
    let expected = console.read(
        "Known SHA-256 fingerprint of this exact deployment PEM file: ",
        false,
    )?;
    let expected = from_hex::<32>(&expected).ok_or(WorkflowError::Invalid)?;
    let mut bytes = Vec::new();
    fs::File::open(path)
        .map_err(|_| WorkflowError::Invalid)?
        .take(32769)
        .read_to_end(&mut bytes)
        .map_err(|_| WorkflowError::Invalid)?;
    if bytes.len() > 32768
        || !bool::from(Sha256::digest(&bytes).as_slice().ct_eq(&expected))
        || !one_certificate(&bytes)
        || reqwest::Certificate::from_pem(&bytes).is_err()
    {
        return Err(WorkflowError::Invalid);
    }
    let confirmation = console.read(
        "To create only the protected trust directory and public CA, enter INSTALL: ",
        false,
    )?;
    if confirmation.as_str() != "INSTALL" {
        return Err(WorkflowError::Invalid);
    }
    let host = ControlDirectory::open(console, true)?;
    if host.read_control()?.is_some() {
        return Err(WorkflowError::Held);
    }
    host.install_ca(&bytes)?;
    console.say("Protected public CA installed; no Owner was enrolled.\r\n")?;
    Ok(())
}

fn one_certificate(bytes: &[u8]) -> bool {
    let Ok(text) = std::str::from_utf8(bytes) else {
        return false;
    };
    let text = text.trim();
    let Some(pem) = text
        .strip_prefix("-----BEGIN CERTIFICATE-----")
        .and_then(|value| value.strip_suffix("-----END CERTIFICATE-----"))
    else {
        return false;
    };
    !pem.trim().is_empty()
        && pem
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'+' | b'/' | b'=' | b'\r' | b'\n'))
}

fn prepare_restore(console: &PrivateConsole) -> Result<(), WorkflowError> {
    let host = ControlDirectory::open(console, false)?;
    let ca = host.ca()?;
    if host.read_enrollment_intent()?.is_some() {
        return Err(WorkflowError::Held);
    }
    let mut current = Control::checked(&host.read_control()?.ok_or(WorkflowError::Held)?)?;
    let paper = verify_current_paper(console, &current)?;
    let cached = host.read_restore_intent()?;
    if current.mode == RecordMode::RecoveryRequired && cached.is_none() {
        let bytes = host.read_inventory(true)?.ok_or(WorkflowError::Held)?;
        let capture = TrustInventory::decode(&bytes).map_err(|_| WorkflowError::Held)?;
        if !capture.latched_capture(
            current.installation_uid,
            current.owner_uid,
            current.authority_epoch,
            current.database.system_identifier,
            current.database.database_oid,
            current.restore_intent_uid,
        ) {
            return Err(WorkflowError::Held);
        }
        console.say("The durable restore latch and current Runtime trust inventory are confirmed. Verify all writers stopped before replacing state.\r\n")?;
        return Ok(());
    }
    let confirm = console.read(
        "Fence this installation for restore preparation only? Enter FENCE: ",
        false,
    )?;
    if confirm.as_str() != "FENCE" {
        return Err(WorkflowError::Invalid);
    }
    let (intent, proof) = match cached.as_deref() {
        Some(bytes) => {
            let intent: Control = serde_json::from_slice(bytes).map_err(|_| WorkflowError::Held)?;
            let uid = intent.pending_operation_uid.ok_or(WorkflowError::Held)?;
            let proof = restore_proof(&paper, uid);
            if !matching_restore_intent(&current, &intent, &proof) {
                return Err(WorkflowError::Held);
            }
            (intent, proof)
        }
        None => {
            let mut intent = current.clone();
            let uid = Uuid::new_v4();
            let proof = restore_proof(&paper, uid);
            intent.start(Mode::RecoveryPending, uid, &proof)?;
            (intent, proof)
        }
    };
    let scope = intent.scope(Mode::RecoveryPending)?;
    let client = OperatorClient::new(&ca, scope.clone(), proof).map_err(|_| WorkflowError::Held)?;
    let intent_bytes = match cached {
        Some(bytes) => {
            // An interrupted invocation may only observe the committed exact outcome.
            client
                .restore_fence(false)
                .map_err(|_| WorkflowError::Held)?;
            bytes
        }
        None => {
            let bytes = serde_json::to_vec(&intent).map_err(|_| WorkflowError::Held)?;
            host.write_restore_intent(&bytes)?;
            if client.restore_fence(true).is_err() {
                client
                    .restore_fence(false)
                    .map_err(|_| WorkflowError::Held)?;
            }
            bytes
        }
    };
    current.mode = RecordMode::RecoveryRequired;
    current.restore_intent_uid = Some(scope.operation_uid);
    current.save(&host, true)?;
    let existing = host
        .read_inventory(true)?
        .map(|raw| TrustInventory::decode(&raw).map_err(|_| WorkflowError::Held))
        .transpose()?;
    if !existing
        .as_ref()
        .is_some_and(|capture| capture.restore_capture_matches(&scope, true))
    {
        if existing
            .as_ref()
            .is_some_and(|capture| !capture.stale_for(&scope))
        {
            return Err(WorkflowError::Held);
        }
        let mut capture = client
            .trust_inventory(true)
            .map_err(|_| WorkflowError::Held)?;
        capture
            .observe_allowlist()
            .map_err(|_| WorkflowError::Held)?;
        host.write_inventory(true, &capture.encode().map_err(|_| WorkflowError::Held)?)?;
    }
    host.clear_restore_intent(&intent_bytes)?;
    console.say("Database guard, durable external latch, and current Runtime trust inventory confirmed. No restore was performed. Stop and verify all writers before using the separate-volume restore runbook.\r\n")?;
    Ok(())
}

fn matching_restore_intent(current: &Control, candidate: &Control, proof: &[u8; 32]) -> bool {
    candidate.version == 1
        && candidate.initialized
        && candidate.mode == RecordMode::RecoveryPending
        && candidate.restore_intent_uid.is_none()
        && current
            .restore_intent_uid
            .is_none_or(|uid| candidate.pending_operation_uid == Some(uid))
        && candidate.installation_uid == current.installation_uid
        && candidate.owner_uid == current.owner_uid
        && candidate.authority_epoch == current.authority_epoch
        && candidate
            .pending_operation_uid
            .is_some_and(|uid| !uid.is_nil())
        && candidate.pending_authority_epoch == current.authority_epoch.checked_add(1)
        && candidate.recovery_code_uid == current.recovery_code_uid
        && candidate.recovery_code_verifier == current.recovery_code_verifier
        && candidate.database.system_identifier == current.database.system_identifier
        && candidate.database.database_oid == current.database.database_oid
        && candidate
            .capability
            .as_ref()
            .is_some_and(|value| value.verifier == digest_hex(proof))
}

/// Derive a dedicated ephemeral restore proof from the current 256-bit paper
/// secret. This permits receipt-only recovery after the private console exits.
fn restore_proof(paper: &[u8; 32], uid: Uuid) -> Zeroizing<[u8; 32]> {
    let mut hasher = Sha256::new();
    hasher.update(b"lighthouse-owner-restore-proof-v1:");
    hasher.update(uid.as_bytes());
    hasher.update(paper);
    Zeroizing::new(hasher.finalize().into())
}

fn verify_current_paper(
    console: &PrivateConsole,
    state: &Control,
) -> Result<Zeroizing<[u8; 32]>, WorkflowError> {
    let entered = console.read("Current paper recovery code (hidden): ", true)?;
    let paper = decode_paper(&entered)?;
    let verifier = from_hex::<32>(state.recovery_code_verifier.as_deref().unwrap_or(""))
        .ok_or(WorkflowError::Held)?;
    if !bool::from(Sha256::digest(&*paper).as_slice().ct_eq(&verifier)) {
        return Err(WorkflowError::Invalid);
    }
    Ok(paper)
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct EnrollmentIntent {
    scope: Scope,
    recovery_code_uid: Uuid,
    recovery_code_verifier: String,
}

impl EnrollmentIntent {
    fn proves_paper(&self, paper: &[u8; 32]) -> bool {
        !self.recovery_code_uid.is_nil()
            && from_hex::<32>(&self.recovery_code_verifier)
                .is_some_and(|digest| bool::from(Sha256::digest(paper).as_slice().ct_eq(&digest)))
    }

    fn matching_ready(&self, current: &Control) -> bool {
        current.version == 1
            && current.mode == RecordMode::Ready
            && current.initialized
            && current.installation_uid == self.scope.installation_uid
            && current.owner_uid == self.scope.owner_uid
            && current.authority_epoch == self.scope.next_epoch
            && current.recovery_code_uid == Some(self.recovery_code_uid)
            && current.recovery_code_verifier.as_deref() == Some(&self.recovery_code_verifier)
            && current.pending_operation_uid.is_none()
            && current.pending_authority_epoch.is_none()
            && current.capability.is_none()
            && current.database.database_oid == self.scope.database.database_oid
            && current.database.system_identifier.to_string()
                == self.scope.database.system_identifier
    }

    fn matching_pending(&self, current: &Control, proof: &[u8; 32]) -> bool {
        let matches_mode = match self.scope.mode {
            Mode::BootstrapPending => {
                current.mode == RecordMode::BootstrapPending && !current.initialized
            }
            Mode::RecoveryPending => {
                current.mode == RecordMode::RecoveryPending && current.initialized
            }
        };
        matches_mode
            && current.version == 1
            && current
                .scope(self.scope.mode)
                .is_ok_and(|scope| scope == self.scope)
            && current
                .capability
                .as_ref()
                .is_some_and(|capability| capability.verifier == digest_hex(proof))
    }
}

fn confirm_enrollment(console: &PrivateConsole) -> Result<(), WorkflowError> {
    let host = ControlDirectory::open(console, false)?;
    let staged = host.read_enrollment_intent()?.ok_or(WorkflowError::Held)?;
    let intent: EnrollmentIntent =
        serde_json::from_slice(&staged).map_err(|_| WorkflowError::Held)?;
    let entered = console.read(
        "New paper recovery code for the pending enrollment (hidden): ",
        true,
    )?;
    let paper = decode_paper(&entered)?;
    if !intent.proves_paper(&paper) {
        return Err(WorkflowError::Invalid);
    }
    let control = host.read_control()?.ok_or(WorkflowError::Held)?;
    let mut state: Control = serde_json::from_slice(&control).map_err(|_| WorkflowError::Held)?;
    if !intent.matching_ready(&state) {
        let proof = enrollment_proof(&paper, intent.scope.operation_uid);
        if !intent.matching_pending(&state, &proof) {
            return Err(WorkflowError::Held);
        }
        let client = OperatorClient::new(&host.ca()?, intent.scope.clone(), proof)
            .map_err(|_| WorkflowError::Held)?;
        // This command never issues an authenticator prompt or repeats a write.
        let digest = inventory_digest(&host, &intent.scope, state.restore_intent_uid)?;
        client
            .receipt(intent.recovery_code_uid, digest.as_deref())
            .map_err(|_| WorkflowError::Held)?;
        state.ready(intent.scope.next_epoch, intent.recovery_code_uid, &paper);
        state.save(&host, true)?;
    }
    host.clear_enrollment_intent(&staged)?;
    console.say("The exact enrollment receipt and local authority were reconciled.\r\n")?;
    Ok(())
}

fn retire_enrollment(console: &PrivateConsole) -> Result<(), WorkflowError> {
    let host = ControlDirectory::open(console, false)?;
    let staged = host.read_enrollment_intent()?.ok_or(WorkflowError::Held)?;
    let intent: EnrollmentIntent =
        serde_json::from_slice(&staged).map_err(|_| WorkflowError::Held)?;
    let entered = console.read(
        "Paper code for this exact interrupted enrollment (hidden): ",
        true,
    )?;
    let paper = decode_paper(&entered)?;
    if !intent.proves_paper(&paper) {
        return Err(WorkflowError::Invalid);
    }
    let original = host.read_control()?.ok_or(WorkflowError::Held)?;
    let mut state: Control = serde_json::from_slice(&original).map_err(|_| WorkflowError::Held)?;
    let proof = enrollment_proof(&paper, intent.scope.operation_uid);
    if !intent.matching_pending(&state, &proof) {
        return Err(WorkflowError::Held);
    }
    if intent.scope.mode == Mode::RecoveryPending {
        verify_current_paper(console, &state)?;
    }
    let confirm = console.read(
        "Retire only this expired, uncommitted enrollment? Enter RETIRE: ",
        false,
    )?;
    if confirm.as_str() != "RETIRE" {
        return Err(WorkflowError::Invalid);
    }
    let client = OperatorClient::new(&host.ca()?, intent.scope.clone(), proof)
        .map_err(|_| WorkflowError::Held)?;
    client.abandon_expired().map_err(|_| WorkflowError::Held)?;
    match intent.scope.mode {
        Mode::BootstrapPending => host.remove_uninitialized_control(&original)?,
        Mode::RecoveryPending => {
            state.mode = RecordMode::RecoveryRequired;
            state.pending_operation_uid = None;
            state.pending_authority_epoch = None;
            state.capability = None;
            state.save(&host, true)?;
        }
    }
    host.clear_enrollment_intent(&staged)?;
    console.say(
        "The expired operation was retired, not activated. Ordinary access stays locked.\r\n",
    )?;
    Ok(())
}

fn enrollment_proof(paper: &[u8; 32], uid: Uuid) -> Zeroizing<[u8; 32]> {
    let mut hasher = Sha256::new();
    hasher.update(b"lighthouse-owner-enrollment-proof-v1:");
    hasher.update(uid.as_bytes());
    hasher.update(paper);
    Zeroizing::new(hasher.finalize().into())
}

fn enroll(console: &PrivateConsole, mode: Mode) -> Result<(), WorkflowError> {
    let host = ControlDirectory::open(console, false)?;
    let ca = host.ca()?;
    if host.read_enrollment_intent()?.is_some() {
        return Err(WorkflowError::Held);
    }
    let current = host.read_control()?;
    let database = match mode {
        Mode::BootstrapPending if current.is_none() => read_stamp(console)?,
        Mode::BootstrapPending => return Err(WorkflowError::Held),
        Mode::RecoveryPending => {
            let state = Control::checked(current.as_deref().ok_or(WorkflowError::Held)?)?;
            let _paper = verify_current_paper(console, &state)?;
            if host.read_restore_intent()?.is_some() {
                return Err(WorkflowError::Held);
            }
            if state.mode == RecordMode::RecoveryRequired {
                read_stamp(console)?
            } else {
                state.database
            }
        }
    };
    let mut state = match current.as_deref() {
        Some(bytes) => Control::checked(bytes)?,
        None => Control {
            version: 1,
            installation_uid: Uuid::new_v4(),
            owner_uid: Uuid::new_v4(),
            authority_epoch: 1,
            initialized: false,
            recovery_code_uid: None,
            recovery_code_verifier: None,
            database: ControlDatabase {
                system_identifier: 0,
                database_oid: 0,
            },
            mode: RecordMode::BootstrapPending,
            pending_operation_uid: None,
            pending_authority_epoch: None,
            restore_intent_uid: None,
            capability: None,
        },
    };
    state.database = database;
    let confirm = console.read("This will enroll a new Windows Hello credential and replace prior authority if recovering. Enter ENROLL: ", false)?;
    if confirm.as_str() != "ENROLL" {
        return Err(WorkflowError::Invalid);
    }
    let paper = random_secret()?;
    let printed = paper_form(&paper);
    console.say("Write this new recovery code on paper. Do not copy it to a file or chat:\r\n")?;
    console.say(&printed)?;
    let copied = console.read(
        "\r\nRe-enter the new paper code (hidden) to confirm custody: ",
        true,
    )?;
    if !bool::from(decode_paper(&copied)?.as_slice().ct_eq(paper.as_slice())) {
        return Err(WorkflowError::Invalid);
    }
    let recovery = Uuid::new_v4();
    let uid = Uuid::new_v4();
    let capability = enrollment_proof(&paper, uid);
    state.start(mode, uid, &capability)?;
    let scope = state.scope(mode)?;
    let client =
        OperatorClient::new(&ca, scope.clone(), capability).map_err(|_| WorkflowError::Held)?;
    let intent = EnrollmentIntent {
        scope: scope.clone(),
        recovery_code_uid: recovery,
        recovery_code_verifier: digest_hex(&*paper),
    };
    let staged = serde_json::to_vec(&intent).map_err(|_| WorkflowError::Held)?;
    // No enrollment request can run unless both protected records were persisted.
    host.write_enrollment_intent(&staged)?;
    state.save(&host, current.is_some())?;
    if mode == Mode::RecoveryPending {
        capture_for_recovery(&host, &client, &scope, state.restore_intent_uid)?;
    }
    let digest = inventory_digest(&host, &scope, state.restore_intent_uid)?;
    enroll_candidate(
        console,
        &client,
        scope.owner_uid,
        recovery,
        digest.as_deref(),
    )?;
    state.ready(scope.next_epoch, recovery, &paper);
    state.save(&host, true)?;
    host.clear_enrollment_intent(&staged)?;
    console.say("Owner authority confirmed. Sign in from the Lighthouse desktop.\r\n")?;
    Ok(())
}

fn capture_for_recovery(
    host: &ControlDirectory,
    client: &OperatorClient,
    scope: &Scope,
    restore_uid: Option<Uuid>,
) -> Result<(), WorkflowError> {
    let captured = host
        .read_inventory(true)?
        .map(|raw| TrustInventory::decode(&raw).map_err(|_| WorkflowError::Held))
        .transpose()?;
    let inventory = match (restore_uid, captured) {
        (Some(expected), Some(capture)) => capture
            .bind_restore(scope, expected)
            .map_err(|_| WorkflowError::Held)?,
        (Some(_), None) => return Err(WorkflowError::Held),
        (None, Some(capture)) if !capture.stale_for(scope) => return Err(WorkflowError::Held),
        (None, _) => {
            let mut capture = client
                .trust_inventory(false)
                .map_err(|_| WorkflowError::Held)?;
            capture
                .observe_allowlist()
                .map_err(|_| WorkflowError::Held)?;
            capture
        }
    };
    if !inventory.is_final_for(scope, restore_uid) {
        return Err(WorkflowError::Held);
    }
    host.write_inventory(false, &inventory.encode().map_err(|_| WorkflowError::Held)?)?;
    Ok(())
}

fn inventory_digest(
    host: &ControlDirectory,
    scope: &Scope,
    restore_uid: Option<Uuid>,
) -> Result<Option<String>, WorkflowError> {
    if scope.mode == Mode::BootstrapPending {
        return Ok(None);
    }
    let raw = host.read_inventory(false)?.ok_or(WorkflowError::Held)?;
    let inventory = TrustInventory::decode(&raw).map_err(|_| WorkflowError::Held)?;
    if !inventory.is_final_for(scope, restore_uid) {
        return Err(WorkflowError::Held);
    }
    Ok(Some(digest_hex(&raw)))
}

fn enroll_candidate(
    console: &PrivateConsole,
    client: &OperatorClient,
    owner: Uuid,
    recovery: Uuid,
    digest: Option<&str>,
) -> Result<(), WorkflowError> {
    let options = client.begin().map_err(|_| WorkflowError::Held)?;
    let registration = operator_webauthn::register(console.hwnd, owner, options)
        .map_err(|_| WorkflowError::Held)?;
    let assertion = client
        .register(registration)
        .map_err(|_| WorkflowError::Held)?;
    let assertion = assert_with_hello(console.hwnd, assertion).map_err(|_| WorkflowError::Held)?;
    if client
        .finish(assertion.credential, recovery, digest)
        .is_err()
    {
        // A read-only receipt can resolve a dropped acknowledgement; never replay Finish.
        client
            .receipt(recovery, digest)
            .map_err(|_| WorkflowError::Held)?;
    }
    Ok(())
}

fn read_stamp(console: &PrivateConsole) -> Result<ControlDatabase, WorkflowError> {
    let system = console.read(
        "Measured PostgreSQL system identifier (unsigned decimal): ",
        false,
    )?;
    let oid = console.read("Measured current database OID (unsigned decimal): ", false)?;
    let system_identifier = system
        .parse::<u64>()
        .ok()
        .filter(|&value| value > 0 && value.to_string() == *system)
        .ok_or(WorkflowError::Invalid)?;
    let database_oid = oid
        .parse::<u32>()
        .ok()
        .filter(|&value| value > 0 && value.to_string() == *oid)
        .ok_or(WorkflowError::Invalid)?;
    Ok(ControlDatabase {
        system_identifier,
        database_oid,
    })
}

fn random_secret() -> Result<Zeroizing<[u8; 32]>, WorkflowError> {
    let mut bytes = Zeroizing::new([0u8; 32]);
    getrandom::fill(bytes.as_mut()).map_err(|_| WorkflowError::Held)?;
    Ok(bytes)
}

fn expiry() -> Result<String, WorkflowError> {
    let expires = OffsetDateTime::now_utc()
        .checked_add(Duration::seconds(895))
        .ok_or(WorkflowError::Held)?;
    Ok(format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}Z",
        expires.year(),
        u8::from(expires.month()),
        expires.day(),
        expires.hour(),
        expires.minute(),
        expires.second()
    ))
}

fn hex(bytes: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut value = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        value.push(DIGITS[(byte >> 4) as usize] as char);
        value.push(DIGITS[(byte & 15) as usize] as char);
    }
    value
}

fn digest_hex(value: &[u8]) -> String {
    hex(&Sha256::digest(value))
}

fn from_hex<const N: usize>(value: &str) -> Option<[u8; N]> {
    if value.len() != N * 2
        || !value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return None;
    }
    let mut result = [0u8; N];
    for (i, byte) in result.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&value[2 * i..2 * i + 2], 16).ok()?;
    }
    Some(result)
}

fn paper_form(value: &[u8; 32]) -> Zeroizing<String> {
    let payload = Zeroizing::new(hex(value));
    let check = hex(&Sha256::digest(value)[..4]);
    let mut form = Zeroizing::new(String::with_capacity(80));
    for group in payload.as_bytes().chunks_exact(8) {
        form.push_str(std::str::from_utf8(group).unwrap_or_default());
        form.push('-');
    }
    form.push_str(&check);
    form
}

fn decode_paper(value: &str) -> Result<Zeroizing<[u8; 32]>, WorkflowError> {
    let joined = Zeroizing::new(value.replace('-', ""));
    if joined.len() != 72 || !joined.is_ascii() {
        return Err(WorkflowError::Invalid);
    }
    let payload = Zeroizing::new(from_hex::<32>(&joined[..64]).ok_or(WorkflowError::Invalid)?);
    let checksum = from_hex::<4>(&joined[64..]).ok_or(WorkflowError::Invalid)?;
    if !bool::from(Sha256::digest(&*payload)[..4].ct_eq(&checksum))
        || !bool::from(paper_form(&payload).as_bytes().ct_eq(value.as_bytes()))
    {
        return Err(WorkflowError::Invalid);
    }
    Ok(payload)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paper_code_checksum_and_grouping() {
        let code = [42u8; 32];
        let rendered = paper_form(&code);
        assert_eq!(*decode_paper(&rendered).unwrap(), code);
        assert!(decode_paper(&rendered.replace('-', "")).is_err());
        let altered = format!("0{}", &rendered[1..]);
        assert!(decode_paper(&altered).is_err());
    }

    #[test]
    fn enrollment_resume_proof_is_specific_to_operation_and_distinct_from_restore() {
        let paper = [55u8; 32];
        let uid = Uuid::new_v4();
        assert_eq!(
            *enrollment_proof(&paper, uid),
            *enrollment_proof(&paper, uid)
        );
        assert_ne!(*enrollment_proof(&paper, uid), *restore_proof(&paper, uid));
        assert_ne!(
            *enrollment_proof(&paper, uid),
            *enrollment_proof(&paper, Uuid::new_v4())
        );
        assert_ne!(
            *enrollment_proof(&paper, uid),
            *enrollment_proof(&[56u8; 32], uid)
        );
    }

    #[test]
    fn only_one_pem_block_may_become_public_ca() {
        let sample = b"-----BEGIN CERTIFICATE-----\nZm9v\n-----END CERTIFICATE-----";
        assert!(one_certificate(sample));
        assert!(!one_certificate(
            &[sample.as_slice(), sample.as_slice()].concat()
        ));
        assert!(!one_certificate(
            &[sample.as_slice(), b"\n-----BEGIN PRIVATE KEY-----"].concat()
        ));
    }
}
