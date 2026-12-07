//! Public native desktop projections. No provider credential or transport bearer reaches React.

use serde::Serialize;

pub const METADATA_TIMEOUT_SECONDS: u64 = 20;
pub const PROVIDER_TIMEOUT_SECONDS: u64 = 75;

/// Safe classified RPC failure; ambiguous mutations require readback, never automatic replay.
#[derive(Debug, Serialize)]
pub struct DesktopFailure {
    pub code: String,
    pub detail: String,
    pub outcome_unknown: bool,
    pub retry_after: Option<u32>,
}

/// Persistent Project metadata and lifecycle. External numeric identity stays decimal text.
#[derive(Debug, Serialize)]
pub struct Project {
    pub uid: String,
    pub repo_account_uid: String,
    pub github_repository_id: String,
    pub github_repository: String,
    pub name: String,
    pub description: String,
    pub state: String,
}

/// Metadata alone does not establish current GitHub authorization.
#[derive(Debug, Serialize)]
pub struct RepoAccount {
    pub uid: String,
    pub github_id: String,
    pub login: String,
    pub account_type: String,
    pub label: String,
}

#[derive(Debug, Serialize)]
pub struct GithubConfiguration {
    pub configured: bool,
    pub can_start: bool,
    pub message: String,
}

#[derive(Debug, Serialize)]
pub struct AuthorizedUser {
    pub id: String,
    pub login: String,
}

/// Existing finite authorization attempt and public user instructions, without device/access tokens.
#[derive(Debug, Serialize)]
pub struct AuthorizationState {
    pub attempt_id: String,
    pub status: String,
    pub message: String,
    pub user_code: Option<String>,
    pub verification_uri: Option<String>,
    pub expires_in: u32,
    pub next_poll_in: u32,
    pub can_save: bool,
    pub authorized_user: Option<AuthorizedUser>,
    pub installation_url: String,
}

#[derive(Debug, Serialize)]
pub struct AccountCandidate {
    pub candidate_id: String,
    pub login: String,
    pub account_type: String,
    pub repo_account_uid: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct AuthorizationCheck {
    pub state: String,
    pub message: String,
    pub checked_at: Option<f64>,
}

#[derive(Debug, Serialize)]
pub struct AccountRegistration {
    pub account: RepoAccount,
    pub already_registered: bool,
    pub authorization: AuthorizationCheck,
    pub warning: String,
}

/// An inactive registration remains registered and offers the same Project's reactivation.
#[derive(Debug, Serialize)]
pub struct RepositorySelection {
    pub github_repository_id: String,
    pub github_owner_id: String,
    pub name: String,
    pub full_name: String,
    pub description: String,
    pub private: bool,
    pub already_registered: bool,
    pub project_uid: Option<String>,
    pub project_state: Option<String>,
}

/// Owner-selected identity and descriptive input, without provider evidence or credentials.
#[derive(Debug, serde::Deserialize)]
pub struct ProjectRegistration {
    pub repo_account_uid: String,
    pub github_repository_id: String,
    pub name: String,
    pub description: String,
}
