//! Safe native enrollment result contract for MVP-02B's Tauri command.
//!
//! The command owns Issue -> Redeem -> protected file save -> ConfirmSaved.
//! It serializes only these fields to React, after actual save confirmation.
//! Download handles and private bytes remain inside Rust's gRPC/save operation.
//! This source contract is compiled by the isolated language smoke; no Tauri
//! command or network/file operation is mounted by this contract PR.

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CredentialSaveOutcome {
    /// A file was saved; Node authentication has not been established by saving.
    SavedAwaitingAuthentication,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CredentialSaveResult {
    /// Canonical stable Runtime UUID string.
    pub runtime_uid: String,
    /// Canonical newly issued credential UUID string.
    pub credential_uid: String,
    /// The expected `<runtime_uid>.pem` basename, without key bytes or handles.
    pub filename: String,
    /// Serialize as `saved_awaiting_authentication` in the native IPC adapter.
    pub outcome: CredentialSaveOutcome,
}

/// Native IPC command concept; only the Runtime UID comes from React.
///
/// MVP-02B implements authenticated gRPC, native destination selection and
/// restrictive save before ConfirmSaved. This temporary stub performs no I/O
/// and cannot report a successful fake enrollment. Do not mount it as working.
pub async fn enroll_runtime_credential(
    _runtime_uid: String,
) -> Result<CredentialSaveResult, String> {
    Err("MVP-02B: native credential save is not implemented".to_owned())
}
