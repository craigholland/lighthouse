//! Translate named native desktop commands over verified Backend TLS.

use std::time::Duration;
use tonic::{Code, Status};

use crate::desktop_contracts as dto;
use crate::native_enrollment::{lighthouse::backend, NativeClient};
use backend::desktop::v1 as wire;

fn failure(code: &str, detail: &str, outcome_unknown: bool, retry_after: Option<u32>) -> dto::DesktopFailure {
    dto::DesktopFailure { code: code.into(), detail: detail.into(), outcome_unknown, retry_after }
}

fn invalid_response() -> dto::DesktopFailure {
    failure("invalid_response", "The Backend returned an invalid desktop response.", false, None)
}

fn invalid_input() -> dto::DesktopFailure {
    failure("invalid_input", "Check the input and try again.", false, None)
}

fn required<T, U: TryFrom<T, Error = dto::DesktopFailure>>(value: Option<T>) -> Result<U, dto::DesktopFailure> {
    value.ok_or_else(invalid_response)?.try_into()
}

fn decimal(id: i64) -> Result<String, dto::DesktopFailure> {
    if id > 0 { Ok(id.to_string()) } else { Err(invalid_response()) }
}

fn parse_decimal(text: &str) -> Result<i64, dto::DesktopFailure> {
    let id = text.parse::<i64>().map_err(|_| invalid_input())?;
    if id > 0 && id.to_string() == text { Ok(id) } else { Err(invalid_input()) }
}

fn one_of(text: String, choices: &[&str]) -> Result<String, dto::DesktopFailure> {
    if choices.contains(&text.as_str()) { Ok(text) } else { Err(invalid_response()) }
}

fn project_state(value: Option<i32>) -> Result<String, dto::DesktopFailure> {
    use backend::participation::v1::ProjectState;
    match value.and_then(|value| ProjectState::try_from(value).ok()) {
        Some(ProjectState::Active) => Ok("ACTIVE".into()),
        Some(ProjectState::Inactive) => Ok("INACTIVE".into()),
        None => Err(invalid_response()),
    }
}

fn rpc_failure(status: Status, mutation: bool) -> dto::DesktopFailure {
    let metadata = status.metadata();
    let get = |key| metadata.get(key).and_then(|value| value.to_str().ok());
    let outcome_unknown = match get("lighthouse-outcome-unknown") {
        Some("true") => true,
        Some("false") => false,
        _ => mutation && matches!(status.code(), Code::Unavailable | Code::DeadlineExceeded | Code::Cancelled | Code::Unknown | Code::Internal),
    };
    let code = match get("lighthouse-code") {
        Some(code @ ("invalid_input" | "not_admitted" | "unauthenticated" | "project_not_found" |
            "account_not_found" | "repository_inaccessible" | "duplicate_repository" |
            "credential_store" | "storage" | "storage_unavailable" | "registration_uncertain" |
            "credential_cleanup" | "unconfigured" | "unknown_attempt" | "inactive_attempt" |
            "invalid_candidate" | "not_authorized" | "identity_changed" | "metadata_conflict" |
            "busy" | "authorization_missing" | "reconnect" | "repository_archived" |
            "authorization_unusable" | "provider_rate_limited" | "provider_invalid_response" |
            "provider_unavailable" | "credential_storage_unavailable")) => code,
        _ if status.code() == Code::ResourceExhausted => "busy",
        _ if status.code() == Code::Unauthenticated => "unauthenticated",
        _ => "unavailable",
    };
    let detail = if outcome_unknown {
        "The operation could not be confirmed. Check current state before trying again."
    } else {
        match code {
            "busy" => "The Backend is busy. Wait for the current operation.",
            "project_not_found" => "This Project could not be found.",
            "account_not_found" => "This Repo Account could not be found.",
            "unauthenticated" => "The native Backend did not accept this desktop.",
            _ => "The desktop operation could not be completed.",
        }
    };
    let retry_after = get("lighthouse-retry-after").and_then(|value| value.parse::<u32>().ok())
        .filter(|value| (1..=i32::MAX as u32).contains(value));
    failure(code, detail, outcome_unknown, retry_after)
}

async fn connect(slow: bool) -> Result<(NativeClient, Duration), dto::DesktopFailure> {
    let timeout = Duration::from_secs(if slow { dto::PROVIDER_TIMEOUT_SECONDS } else { dto::METADATA_TIMEOUT_SECONDS });
    let native = NativeClient::connect_with_timeout(timeout).await.map_err(|_| {
        failure("unavailable", "Cannot reach the verified native Backend.", false, None)
    })?;
    Ok((native, timeout))
}

impl TryFrom<wire::Project> for dto::Project {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::Project) -> Result<Self, Self::Error> {
        Ok(Self {
            uid: v.uid,
            repo_account_uid: v.repo_account_uid,
            github_repository: v.github_repository,
            name: v.name,
            description: v.description,
            github_repository_id: decimal(v.github_repository_id)?,
            state: project_state(v.state)?,
        })
    }
}

impl TryFrom<wire::RepoAccount> for dto::RepoAccount {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::RepoAccount) -> Result<Self, Self::Error> {
        Ok(Self {
            uid: v.uid,
            login: v.login,
            label: v.label,
            github_id: decimal(v.github_id)?,
            account_type: one_of(v.account_type, &["user", "organization"])?,
        })
    }
}

impl TryFrom<wire::GithubConfiguration> for dto::GithubConfiguration {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::GithubConfiguration) -> Result<Self, Self::Error> {
        Ok(Self {
            configured: v.configured,
            can_start: v.can_start,
            message: v.message,
        })
    }
}

impl TryFrom<wire::AuthorizedUser> for dto::AuthorizedUser {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::AuthorizedUser) -> Result<Self, Self::Error> {
        Ok(Self {
            login: v.login,
            id: decimal(v.id)?,
        })
    }
}

impl TryFrom<wire::AuthorizationState> for dto::AuthorizationState {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::AuthorizationState) -> Result<Self, Self::Error> {
        Ok(Self {
            attempt_id: v.attempt_id,
            message: v.message,
            user_code: v.user_code,
            verification_uri: v.verification_uri,
            expires_in: v.expires_in,
            next_poll_in: v.next_poll_in,
            can_save: v.can_save,
            installation_url: v.installation_url,
            status: one_of(v.status, &["pending", "authorized", "denied", "expired", "cancelled", "failed", "completed"])?,
            authorized_user: v.authorized_user.map(TryInto::try_into).transpose()?,
        })
    }
}

impl TryFrom<wire::AccountCandidate> for dto::AccountCandidate {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::AccountCandidate) -> Result<Self, Self::Error> {
        Ok(Self {
            candidate_id: v.candidate_id,
            login: v.login,
            repo_account_uid: v.repo_account_uid,
            account_type: one_of(v.account_type, &["user", "organization"])?,
        })
    }
}

impl TryFrom<wire::AuthorizationCheck> for dto::AuthorizationCheck {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::AuthorizationCheck) -> Result<Self, Self::Error> {
        Ok(Self {
            message: v.message,
            checked_at: v.checked_at,
            state: one_of(v.state, &["completed", "attention", "not_checked", "unavailable"])?,
        })
    }
}

impl TryFrom<wire::AccountRegistration> for dto::AccountRegistration {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::AccountRegistration) -> Result<Self, Self::Error> {
        Ok(Self {
            already_registered: v.already_registered,
            warning: v.warning,
            account: required(v.account)?,
            authorization: required(v.authorization)?,
        })
    }
}

impl TryFrom<wire::RepositorySelection> for dto::RepositorySelection {
    type Error = dto::DesktopFailure;

    fn try_from(v: wire::RepositorySelection) -> Result<Self, Self::Error> {
        Ok(Self {
            name: v.name,
            full_name: v.full_name,
            description: v.description,
            private: v.private,
            already_registered: v.already_registered,
            project_uid: v.project_uid,
            github_repository_id: decimal(v.github_repository_id)?,
            github_owner_id: decimal(v.github_owner_id)?,
            project_state: v.project_state.map(|state| project_state(Some(state))).transpose()?,
        })
    }
}

#[tauri::command]
pub async fn list_projects(state: String) -> Result<Vec<dto::Project>, dto::DesktopFailure> {
    use backend::projects::v1 as api;
    let input = api::ListProjectsRequest { state: match state.as_str() { "ALL" => None, "ACTIVE" => Some(0), "INACTIVE" => Some(1), _ => return Err(invalid_input()) } };
    let (native, timeout) = connect(false).await?;
    let response = api::project_service_client::ProjectServiceClient::new(native.channel.clone())
        .list_projects(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    response.projects.into_iter().map(TryInto::try_into).collect()
}

#[tauri::command]
pub async fn get_project(project_uid: String) -> Result<dto::Project, dto::DesktopFailure> {
    use backend::projects::v1 as api;
    let input = api::GetProjectRequest { project_uid };
    let (native, timeout) = connect(false).await?;
    let response = api::project_service_client::ProjectServiceClient::new(native.channel.clone())
        .get_project(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    required(response.project)
}

#[tauri::command]
pub async fn list_repo_accounts() -> Result<Vec<dto::RepoAccount>, dto::DesktopFailure> {
    use backend::repo_accounts::v1 as api;
    let input = api::ListRepoAccountsRequest {  };
    let (native, timeout) = connect(false).await?;
    let response = api::repo_account_service_client::RepoAccountServiceClient::new(native.channel.clone())
        .list_repo_accounts(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    response.accounts.into_iter().map(TryInto::try_into).collect()
}

#[tauri::command]
pub async fn get_repo_account(repo_account_uid: String) -> Result<dto::RepoAccount, dto::DesktopFailure> {
    use backend::repo_accounts::v1 as api;
    let input = api::GetRepoAccountRequest { repo_account_uid };
    let (native, timeout) = connect(false).await?;
    let response = api::repo_account_service_client::RepoAccountServiceClient::new(native.channel.clone())
        .get_repo_account(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    required(response.account)
}

#[tauri::command]
pub async fn get_github_configuration() -> Result<dto::GithubConfiguration, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::GetConfigurationRequest {  };
    let (native, timeout) = connect(true).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .get_configuration(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    required(response.configuration)
}

#[tauri::command]
pub async fn start_github_authorization() -> Result<dto::AuthorizationState, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::StartAuthorizationRequest {  };
    let (native, timeout) = connect(true).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .start_authorization(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    required(response.authorization)
}

#[tauri::command]
pub async fn get_github_authorization(attempt_id: String) -> Result<dto::AuthorizationState, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::GetAuthorizationRequest { attempt_id };
    let (native, timeout) = connect(false).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .get_authorization(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    required(response.authorization)
}

#[tauri::command]
pub async fn poll_github_authorization(attempt_id: String) -> Result<dto::AuthorizationState, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::PollAuthorizationRequest { attempt_id };
    let (native, timeout) = connect(true).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .poll_authorization(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    required(response.authorization)
}

#[tauri::command]
pub async fn cancel_github_authorization(attempt_id: String) -> Result<dto::AuthorizationState, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::CancelAuthorizationRequest { attempt_id };
    let (native, timeout) = connect(false).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .cancel_authorization(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    required(response.authorization)
}

#[tauri::command]
pub async fn get_github_candidates(attempt_id: String) -> Result<Vec<dto::AccountCandidate>, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::GetCandidatesRequest { attempt_id };
    let (native, timeout) = connect(true).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .get_candidates(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, false))?.into_inner();
    response.candidates.into_iter().map(TryInto::try_into).collect()
}

#[tauri::command]
pub async fn refresh_github_candidates(attempt_id: String) -> Result<Vec<dto::AccountCandidate>, dto::DesktopFailure> {
    use backend::github_authorization::v1 as api;
    let input = api::RefreshCandidatesRequest { attempt_id };
    let (native, timeout) = connect(true).await?;
    let response = api::github_authorization_service_client::GithubAuthorizationServiceClient::new(native.channel.clone())
        .refresh_candidates(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    response.candidates.into_iter().map(TryInto::try_into).collect()
}

#[tauri::command]
pub async fn register_repo_account(attempt_id: String, candidate_id: String, label: String) -> Result<dto::AccountRegistration, dto::DesktopFailure> {
    use backend::repo_account_registration::v1 as api;
    let input = api::RegisterAccountRequest { attempt_id, candidate_id, label };
    let (native, timeout) = connect(true).await?;
    let response = api::repo_account_registration_service_client::RepoAccountRegistrationServiceClient::new(native.channel.clone())
        .register_account(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    required(response.registration)
}

#[tauri::command]
pub async fn check_repo_account_authorization(repo_account_uid: String) -> Result<dto::AuthorizationCheck, dto::DesktopFailure> {
    use backend::account_authorization::v1 as api;
    let input = api::CheckAuthorizationRequest { repo_account_uid };
    let (native, timeout) = connect(true).await?;
    let response = api::account_authorization_service_client::AccountAuthorizationServiceClient::new(native.channel.clone())
        .check_authorization(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    required(response.authorization)
}

#[tauri::command]
pub async fn discover_repositories(repo_account_uid: String) -> Result<Vec<dto::RepositorySelection>, dto::DesktopFailure> {
    use backend::repository_discovery::v1 as api;
    let input = api::DiscoverRepositoriesRequest { repo_account_uid };
    let (native, timeout) = connect(true).await?;
    let response = api::repository_discovery_service_client::RepositoryDiscoveryServiceClient::new(native.channel.clone())
        .discover_repositories(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    response.repositories.into_iter().map(TryInto::try_into).collect()
}

#[tauri::command]
pub async fn register_project(input: dto::ProjectRegistration) -> Result<dto::Project, dto::DesktopFailure> {
    use backend::project_registration::v1 as api;
    let input = api::RegisterProjectRequest { repo_account_uid: input.repo_account_uid, github_repository_id: parse_decimal(&input.github_repository_id)?, name: input.name, description: input.description };
    let (native, timeout) = connect(true).await?;
    let response = api::project_registration_service_client::ProjectRegistrationServiceClient::new(native.channel.clone())
        .register_project(native.request_with_timeout(input, timeout)).await.map_err(|status| rpc_failure(status, true))?.into_inner();
    required(response.project)
}
