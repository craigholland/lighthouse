//! The whitelist returned to React after a native save and confirmation.

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
#[serde(rename_all = "snake_case")]
pub enum CredentialSaveOutcome {
    /// A file was saved; Node authentication has not been established by saving.
    SavedAwaitingAuthentication,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct CredentialSaveResult {
    /// Canonical stable Runtime UUID string.
    pub runtime_uid: String,
    /// Canonical newly issued credential UUID string.
    pub credential_uid: String,
    /// The expected `<runtime_uid>.pem` basename, without key bytes or handles.
    pub filename: String,
    /// Save confirmation, not proof of possession.
    pub outcome: CredentialSaveOutcome,
}
