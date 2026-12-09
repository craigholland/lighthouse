//! Shared verified local Backend transport and generated RPC types.

use std::{env, fs::File, io::Read, time::Duration};

use tonic::{
    metadata::MetadataValue,
    transport::{Certificate, Channel, ClientTlsConfig, Endpoint},
    Request,
};
use zeroize::Zeroizing;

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
            .unwrap_or_else(|_| "50051".into())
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
