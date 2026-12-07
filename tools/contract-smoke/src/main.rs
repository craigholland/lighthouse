// Compile every generated API and round-trip one deliberately unready status.
mod lighthouse {
    pub mod common {
        pub mod v1 {
            include!(concat!(env!("OUT_DIR"), "/lighthouse.common.v1.rs"));
        }
    }
    pub mod backend {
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
    std::fs::write(
        fixture_root.join("message-roundtrip.pb"),
        envelope.encode_to_vec(),
    )?;
    println!("Rust generated APIs compiled; unready status round trip passed");
    Ok(())
}
