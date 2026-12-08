// Compile every generated API and round-trip one deliberately unready status.
mod lighthouse {
    pub mod common {
        pub mod v1 {
            include!(concat!(env!("OUT_DIR"), "/lighthouse.common.v1.rs"));
        }
    }
    pub mod backend {
        pub mod desktop {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.desktop.v1.rs")); }
        }
        pub mod projects {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.projects.v1.rs")); }
        }
        pub mod repo_accounts {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.repo_accounts.v1.rs")); }
        }
        pub mod github_authorization {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.github_authorization.v1.rs")); }
        }
        pub mod repo_account_registration {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.repo_account_registration.v1.rs")); }
        }
        pub mod account_authorization {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.account_authorization.v1.rs")); }
        }
        pub mod repository_discovery {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.repository_discovery.v1.rs")); }
        }
        pub mod project_registration {
            pub mod v1 { include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.project_registration.v1.rs")); }
        }
        pub mod node_administration {
            pub mod v1 {
                include!(concat!(env!("OUT_DIR"), "/lighthouse.backend.node_administration.v1.rs"));
            }
        }
        pub mod runtime_credentials {
            pub mod v1 {
                include!(concat!(
                    env!("OUT_DIR"),
                    "/lighthouse.backend.runtime_credentials.v1.rs"
                ));
            }
        }
        pub mod registry {
            pub mod v1 {
                include!(concat!(
                    env!("OUT_DIR"),
                    "/lighthouse.backend.registry.v1.rs"
                ));
            }
        }
        pub mod participation {
            pub mod v1 {
                include!(concat!(
                    env!("OUT_DIR"),
                    "/lighthouse.backend.participation.v1.rs"
                ));
            }
        }
        pub mod communications {
            pub mod v1 {
                include!(concat!(
                    env!("OUT_DIR"),
                    "/lighthouse.backend.communications.v1.rs"
                ));
            }
        }
    }
    pub mod node {
        pub mod messaging {
            pub mod v1 {
                include!(concat!(env!("OUT_DIR"), "/lighthouse.node.messaging.v1.rs"));
            }
        }
        pub mod runtime {
            pub mod v1 {
                include!(concat!(env!("OUT_DIR"), "/lighthouse.node.runtime.v1.rs"));
            }
        }
        pub mod administration {
            pub mod v1 {
                include!(concat!(
                    env!("OUT_DIR"),
                    "/lighthouse.node.administration.v1.rs"
                ));
            }
        }
    }
}

use lighthouse::node::administration::v1::GetStatusResponse;
use prost::Message;

#[path = "../../../src/frontend/src-tauri/src/credential_enrollment.rs"]
#[allow(dead_code)]
mod credential_enrollment;

#[path = "../../../src/frontend/src-tauri/src/conversation_contracts.rs"]
#[allow(dead_code)]
mod conversation_contracts;

#[path = "../../../src/frontend/src-tauri/src/desktop_contracts.rs"]
#[allow(dead_code)]
mod desktop_contracts;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 3 {
        return Err("expected input and output contract fixture paths".into());
    }
    let status = GetStatusResponse::decode(std::fs::read(&args[1])?.as_slice())?;
    if status.ready || status.postgres_ready || status.redis_ready {
        return Err("contract fixture must not claim live readiness".into());
    }
    std::fs::write(&args[2], status.encode_to_vec())?;
    let fixture_root = std::path::Path::new(&args[1])
        .parent()
        .ok_or("missing fixture root")?;
    let envelope = lighthouse::common::v1::Envelope::decode(
        std::fs::read(fixture_root.join("message.pb"))?.as_slice(),
    )?;
    let project = lighthouse::backend::desktop::v1::Project::decode(
        std::fs::read(fixture_root.join("project.pb"))?.as_slice(),
    )?;
    let view = desktop_contracts::Project {
        uid: project.uid.clone(), repo_account_uid: project.repo_account_uid.clone(),
        github_repository_id: project.github_repository_id.to_string(),
        github_repository: project.github_repository.clone(), name: project.name.clone(),
        description: project.description.clone(), state: "ACTIVE".into(),
    };
    if view.github_repository_id != "9007199254740993" || project.state != Some(0) {
        return Err("desktop contract lost external ID or zero-state presence".into());
    }
    std::fs::write(fixture_root.join("project-roundtrip.pb"), project.encode_to_vec())?;
    std::fs::write(
        fixture_root.join("message-roundtrip.pb"),
        envelope.encode_to_vec(),
    )?;
    println!("Rust generated APIs compiled; unready status round trip passed");
    Ok(())
}
