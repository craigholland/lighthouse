//! Call the verified local Backend; never serialize a handle or key to the WebView.

use std::{env, fs::File, io::Read, time::Duration};

use serde::Serialize;
use tonic::{
    metadata::MetadataValue,
    transport::{Certificate, Channel, ClientTlsConfig, Endpoint},
    Request, Status,
};
use uuid::Uuid;
use zeroize::Zeroizing;

use crate::{
    credential_enrollment::{CredentialSaveOutcome, CredentialSaveResult},
    protected_save,
};

pub(super) mod lighthouse {
    pub mod common {
        pub mod v1 {
            tonic::include_proto!("lighthouse.common.v1");
        }
    }
    pub mod backend {
        pub mod desktop {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.desktop.v1"); }
        }
        pub mod projects {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.projects.v1"); }
        }
        pub mod repo_accounts {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.repo_accounts.v1"); }
        }
        pub mod github_authorization {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.github_authorization.v1"); }
        }
        pub mod repo_account_registration {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.repo_account_registration.v1"); }
        }
        pub mod account_authorization {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.account_authorization.v1"); }
        }
        pub mod repository_discovery {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.repository_discovery.v1"); }
        }
        pub mod project_registration {
            pub mod v1 { tonic::include_proto!("lighthouse.backend.project_registration.v1"); }
        }
        pub mod node_administration {
            pub mod v1 {
                tonic::include_proto!("lighthouse.backend.node_administration.v1");
            }
        }
        pub mod communications {
            pub mod v1 {
                tonic::include_proto!("lighthouse.backend.communications.v1");
            }
        }
        pub mod participation {
            pub mod v1 {
                tonic::include_proto!("lighthouse.backend.participation.v1");
            }
        }
        pub mod registry {
            pub mod v1 {
                tonic::include_proto!("lighthouse.backend.registry.v1");
            }
        }
        pub mod runtime_credentials {
            pub mod v1 {
                tonic::include_proto!("lighthouse.backend.runtime_credentials.v1");
            }
        }
    }
    pub mod node {
        pub mod administration {
            pub mod v1 {
                tonic::include_proto!("lighthouse.node.administration.v1");
            }
        }
        pub mod runtime {
            pub mod v1 {
                tonic::include_proto!("lighthouse.node.runtime.v1");
            }
        }
    }
}
use lighthouse::backend::{registry::v1 as reg, runtime_credentials::v1 as keys};

pub(super) struct NativeClient {
    pub(super) channel: Channel,
    bearer: MetadataValue<tonic::metadata::Ascii>,
}

impl NativeClient {
    pub(super) async fn connect() -> Result<Self, String> {
        Self::connect_with_timeout(Duration::from_secs(20)).await
    }

    /// Keep provider-backed desktop calls bounded without inheriting enrollment's short budget.
    pub(super) async fn connect_with_timeout(timeout: Duration) -> Result<Self, String> {
        let port = env::var("LIGHTHOUSE_ENROLLMENT_PORT")
            .unwrap_or_else(|_| "8001".into())
            .parse::<u16>()
            .ok()
            .filter(|port| *port > 0)
            .ok_or("Invalid native enrollment port")?;
        let token = Zeroizing::new(config("TOKEN_FILE", 258)?);
        let token = std::str::from_utf8(&token)
            .map_err(|_| "Invalid native enrollment configuration")?
            .trim_end_matches(['\r', '\n']);
        if !(32..=256).contains(&token.len()) || token.bytes().any(|b| !(33..=126).contains(&b)) {
            return Err("Invalid native enrollment configuration".into());
        }
        let header = Zeroizing::new(format!("Bearer {token}"));
        let mut bearer = MetadataValue::try_from(header.as_str())
            .map_err(|_| "Invalid native enrollment configuration")?;
        bearer.set_sensitive(true);
        let endpoint = Endpoint::from_shared(format!("https://127.0.0.1:{port}"))
            .map_err(|_| "Invalid native enrollment endpoint")?
            .connect_timeout(Duration::from_secs(5))
            .timeout(timeout)
            .tls_config(
                ClientTlsConfig::new()
                    .domain_name("localhost")
                    .ca_certificate(Certificate::from_pem(config("CA_FILE", 65_536)?)),
            )
            .map_err(|_| "Invalid native enrollment TLS configuration")?;
        let channel = endpoint
            .connect()
            .await
            .map_err(|_| "Native enrollment TLS connection unavailable")?;
        Ok(Self { channel, bearer })
    }

    pub(super) fn request<T>(&self, message: T) -> Request<T> {
        self.request_with_timeout(message, Duration::from_secs(20))
    }

    /// Apply the same deliberate operation budget to the RPC as its channel endpoint.
    pub(super) fn request_with_timeout<T>(&self, message: T, timeout: Duration) -> Request<T> {
        let mut request = Request::new(message);
        request.set_timeout(timeout);
        request
            .metadata_mut()
            .insert("authorization", self.bearer.clone());
        request
    }

    fn registry(&self) -> reg::registry_service_client::RegistryServiceClient<Channel> {
        reg::registry_service_client::RegistryServiceClient::new(self.channel.clone())
    }

    fn credentials(
        &self,
    ) -> keys::runtime_credential_service_client::RuntimeCredentialServiceClient<Channel> {
        keys::runtime_credential_service_client::RuntimeCredentialServiceClient::new(
            self.channel.clone(),
        )
    }
}

fn config(label: &str, maximum: u64) -> Result<Vec<u8>, String> {
    let error = || "Native enrollment configuration is missing or invalid".to_owned();
    let path = env::var_os(format!("LIGHTHOUSE_ENROLLMENT_{label}")).ok_or_else(error)?;
    let mut bytes = Vec::new();
    File::open(path)
        .map_err(|_| error())?
        .take(maximum + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| error())?;
    if bytes.is_empty() || bytes.len() as u64 > maximum {
        return Err(error());
    }
    Ok(bytes)
}

fn checked_uid(value: &str) -> Result<(), String> {
    match Uuid::parse_str(value) {
        Ok(uid) if uid.to_string() == value => Ok(()),
        _ => Err("Invalid registry identity".into()),
    }
}

fn safe_error(status: Status) -> String {
    use tonic::Code;
    if status
        .metadata()
        .get("lighthouse-outcome-unknown")
        .is_some_and(|v| v == "true")
    {
        return "Outcome unknown. Refresh the registry before deciding whether to replace.".into();
    }
    match status.code() {
        Code::Unauthenticated => "Native client credential was rejected",
        Code::InvalidArgument => "Invalid registry input",
        Code::NotFound => "Registry identity not found",
        Code::FailedPrecondition => "Refresh the registry and inspect the current credential",
        _ => "Native enrollment operation failed. Refresh before retrying",
    }
    .into()
}

/// Serializable Owner view containing only administrative facts.
#[derive(Serialize)]
pub struct RegistrySnapshot {
    machine_name: Option<String>,
    agents: Vec<Agent>,
    runtimes: Vec<Runtime>,
}

#[derive(Serialize)]
struct Agent {
    uid: String,
    name: String,
}

#[derive(Serialize)]
struct Runtime {
    uid: String,
    name: String,
    lifecycle: String,
    has_credential: bool,
}

fn snapshot(value: Option<reg::RegistrySnapshot>) -> Result<RegistrySnapshot, String> {
    let value = value.ok_or("Registry response is incomplete")?;
    Ok(RegistrySnapshot {
        machine_name: value
            .installation
            .and_then(|local| local.machine)
            .map(|machine| machine.name),
        agents: value
            .agents
            .into_iter()
            .map(|agent| Agent {
                uid: agent.uid,
                name: agent.name,
            })
            .collect(),
        runtimes: value
            .runtimes
            .into_iter()
            .map(|runtime| Runtime {
                uid: runtime.uid,
                name: runtime.name,
                lifecycle: runtime
                    .lifecycle
                    .and_then(|v| reg::RuntimeLifecycle::try_from(v).ok())
                    .map(|mode| {
                        mode.as_str_name()
                            .trim_start_matches("RUNTIME_LIFECYCLE_")
                            .to_owned()
                    })
                    .unwrap_or_else(|| "UNKNOWN".into()),
                has_credential: runtime.credential_ref.is_some(),
            })
            .collect(),
    })
}

#[tauri::command]
pub async fn registry_snapshot() -> Result<RegistrySnapshot, String> {
    let client = NativeClient::connect().await?;
    snapshot(
        client
            .registry()
            .get_registry(client.request(reg::GetRegistryRequest {}))
            .await
            .map_err(safe_error)?
            .into_inner()
            .snapshot,
    )
}

#[tauri::command]
pub async fn initialize_local_installation(
    machine_name: String,
) -> Result<RegistrySnapshot, String> {
    let client = NativeClient::connect().await?;
    snapshot(
        client
            .registry()
            .initialize_local_installation(
                client.request(reg::InitializeLocalInstallationRequest { machine_name }),
            )
            .await
            .map_err(safe_error)?
            .into_inner()
            .snapshot,
    )
}

#[tauri::command]
pub async fn register_registry_agent(
    name: String,
    description: String,
) -> Result<RegistrySnapshot, String> {
    let client = NativeClient::connect().await?;
    snapshot(
        client
            .registry()
            .register_agent(client.request(reg::RegisterAgentRequest { name, description }))
            .await
            .map_err(safe_error)?
            .into_inner()
            .snapshot,
    )
}

#[tauri::command]
pub async fn register_registry_runtime(
    agent_uid: String,
    name: String,
    integration_key: String,
) -> Result<RegistrySnapshot, String> {
    checked_uid(&agent_uid)?;
    let client = NativeClient::connect().await?;
    snapshot(
        client
            .registry()
            .register_runtime(client.request(reg::RegisterRuntimeRequest {
                agent_uid,
                name,
                integration_key,
            }))
            .await
            .map_err(safe_error)?
            .into_inner()
            .snapshot,
    )
}

/// Choose a directory before issuing; a cancelled picker changes nothing.
#[tauri::command]
pub async fn enroll_runtime_credential(
    runtime_uid: String,
) -> Result<CredentialSaveResult, String> {
    if !cfg!(any(windows, target_os = "linux")) {
        return Err("Protected Runtime save is not verified on this platform".into());
    }
    checked_uid(&runtime_uid)?;
    let folder = rfd::AsyncFileDialog::new()
        .set_title("Choose a protected folder for the Runtime key")
        .pick_folder()
        .await
        .ok_or("Save cancelled; no credential was issued")?;
    enroll_into_directory(runtime_uid, folder.path()).await
}

async fn enroll_into_directory(
    runtime_uid: String,
    directory: &std::path::Path,
) -> Result<CredentialSaveResult, String> {
    checked_uid(&runtime_uid)?;
    #[cfg(target_os = "linux")]
    protected_save::validate_private_directory(directory).map_err(|_| {
        "Choose an existing Linux folder owned by this user with mode 0700; no credential was issued"
    })?;
    let filename = format!("{runtime_uid}.pem");
    let path = directory.join(&filename);
    if path.symlink_metadata().is_ok() {
        return Err(
            "The key file already exists. Choose a different folder; files are never overwritten."
                .into(),
        );
    }
    let client = NativeClient::connect().await?;
    let mut rpc = client.credentials();
    let issued = rpc
        .issue_credential(client.request(keys::IssueCredentialRequest {
            runtime_uid: runtime_uid.clone(),
        }))
        .await
        .map_err(safe_error)?
        .into_inner();
    let summary = issued
        .summary
        .ok_or("Issue returned no confirmation; inspect the registry")?;
    let credential_uid = summary
        .credential_uid
        .ok_or("Issue returned no credential; inspect the registry")?;
    checked_uid(&credential_uid)?;
    if summary.runtime_uid != runtime_uid {
        return Err("Issue returned a different Runtime; inspect the registry".into());
    }
    let downloaded = rpc
        .redeem_credential(client.request(keys::RedeemCredentialRequest {
            runtime_uid: runtime_uid.clone(),
            credential_uid: credential_uid.clone(),
            download_handle: issued.download_handle,
        }))
        .await
        .map_err(safe_error)?
        .into_inner();
    {
        let pem = Zeroizing::new(downloaded.private_key_pem);
        if downloaded.runtime_uid != runtime_uid
            || downloaded.credential_uid != credential_uid
            || downloaded.filename != filename
            || pem.is_empty()
            || pem.len() > 4096
        {
            return Err("Invalid key response; inspect the registry before replacing".into());
        }
        protected_save::save_exclusive(&path, &pem).map_err(|_| {
            "Protected save failed; inspect the registry and destination before replacing"
        })?;
    }
    let confirmed = rpc
        .confirm_credential_saved(client.request(keys::ConfirmCredentialSavedRequest {
            runtime_uid: runtime_uid.clone(),
            credential_uid: credential_uid.clone(),
        }))
        .await
        .map_err(|_| {
            "The file was saved but Backend confirmation failed. Inspect both before replacing."
        })?
        .into_inner()
        .summary;
    if !confirmed.is_some_and(|value| {
        value.runtime_uid == runtime_uid
            && value.credential_uid.as_deref() == Some(credential_uid.as_str())
            && value.saved_datetime.is_some()
    }) {
        return Err("The file was saved but Backend confirmation is incomplete. Inspect both before replacing.".into());
    }
    Ok(CredentialSaveResult {
        runtime_uid,
        credential_uid,
        filename,
        outcome: CredentialSaveOutcome::SavedAwaitingAuthentication,
    })
}

#[tauri::command]
pub async fn suspend_runtime(runtime_uid: String) -> Result<RegistrySnapshot, String> {
    checked_uid(&runtime_uid)?;
    let client = NativeClient::connect().await?;
    snapshot(client.registry().suspend_runtime(client.request(reg::SuspendRuntimeRequest {
        runtime_uid,
    })).await.map_err(safe_error)?.into_inner().snapshot)
}

#[tauri::command]
pub async fn reactivate_runtime(runtime_uid: String) -> Result<RegistrySnapshot, String> {
    checked_uid(&runtime_uid)?;
    let client = NativeClient::connect().await?;
    snapshot(client.registry().reactivate_runtime(client.request(reg::ReactivateRuntimeRequest {
        runtime_uid,
    })).await.map_err(safe_error)?.into_inner().snapshot)
}

#[tauri::command]
pub async fn retire_runtime(runtime_uid: String) -> Result<RegistrySnapshot, String> {
    checked_uid(&runtime_uid)?;
    let client = NativeClient::connect().await?;
    snapshot(client.registry().retire_runtime(client.request(reg::RetireRuntimeRequest {
        runtime_uid,
    })).await.map_err(safe_error)?.into_inner().snapshot)
}

#[tauri::command]
pub async fn revoke_runtime_credential(runtime_uid: String) -> Result<RegistrySnapshot, String> {
    checked_uid(&runtime_uid)?;
    let client = NativeClient::connect().await?;
    client.credentials().revoke_credential(client.request(keys::RevokeCredentialRequest {
        runtime_uid,
    })).await.map_err(safe_error)?;
    snapshot(client.registry().get_registry(client.request(reg::GetRegistryRequest {}))
        .await.map_err(safe_error)?.into_inner().snapshot)
}

#[cfg(all(test, any(windows, target_os = "linux")))]
mod tests {
    /// Connect to the disposable live TLS replay path using the native client.
    #[test]
    #[ignore = "requires a disposable replay fixture and TLS listener"]
    #[cfg(windows)]
    fn native_conversation_replay() {
        use crate::native_communications::get_project_changes;

        let uid = std::env::var("LIGHTHOUSE_TEST_NATIVE_PROJECT_UID").unwrap();
        tauri::async_runtime::block_on(async {
            let first = get_project_changes(uid.clone(), String::new(), 1).await.unwrap();
            assert!(first.has_more && first.entries.len() == 1);
            let next = get_project_changes(uid, first.next_cursor, 1).await.unwrap();
            assert!(!next.has_more && next.entries.len() == 1);
            assert_ne!(first.entries[0].envelope.message.uid, next.entries[0].envelope.message.uid);
        });
    }

    /// Exercise the project's native lifecycle command through the disposable TLS listener.
    #[test]
    #[ignore = "requires a disposable synthetic Project and TLS listener"]
    #[cfg(windows)]
    fn native_project_lifecycle() {
        use crate::native_communications::{deactivate_project, get_project_lifecycle, reactivate_project};

        let uid = std::env::var("LIGHTHOUSE_TEST_NATIVE_PROJECT_UID").unwrap();
        tauri::async_runtime::block_on(async {
            let initial = get_project_lifecycle(uid.clone()).await.unwrap();
            assert_eq!((&initial.project_uid, initial.state.as_str()), (&uid, "ACTIVE"));
            assert_eq!(deactivate_project(uid.clone()).await.unwrap().state, "INACTIVE");
            assert_eq!(get_project_lifecycle(uid.clone()).await.unwrap().state, "INACTIVE");
            assert_eq!(reactivate_project(uid).await.unwrap(), initial);
        });
    }

    /// Opt-in actual TLS/PG integration, invoked by the synthetic fixture only.
    #[test]
    #[ignore = "requires the disposable TLS enrollment fixture"]
    fn native_round_trip() {
        let uid = std::env::var("LIGHTHOUSE_TEST_NATIVE_RUNTIME_UID").unwrap();
        let directory = std::env::var_os("LIGHTHOUSE_TEST_NATIVE_DESTINATION").unwrap();
        let result = tauri::async_runtime::block_on(super::enroll_into_directory(
            uid.clone(),
            std::path::Path::new(&directory),
        ))
        .expect("native enrollment failed");
        assert_eq!(result.runtime_uid, uid);
        assert_eq!(result.filename, format!("{uid}.pem"));
        assert_eq!(
            result.outcome,
            crate::credential_enrollment::CredentialSaveOutcome::SavedAwaitingAuthentication
        );
    }
}
