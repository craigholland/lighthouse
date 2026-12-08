//! Generate the approved native gRPC contracts from the shared Protobuf sources.

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = std::path::Path::new("../../../proto");
    // Tauri emits its own file watches; include schemas so a warm native build
    // cannot silently retain generated bindings from the previous contract.
    println!("cargo:rerun-if-changed={}", root.display());
    let compiler = protoc_bin_vendored::protoc_bin_path()?;
    let include = protoc_bin_vendored::include_path()?;
    let sources = [
        root.join("lighthouse/common/v1/node.proto"),
        root.join("lighthouse/backend/registry/v1/registry.proto"),
        root.join("lighthouse/backend/runtime_credentials/v1/runtime_credentials.proto"),
        root.join("lighthouse/common/v1/communication.proto"),
        root.join("lighthouse/backend/desktop/v1/desktop.proto"),
        root.join("lighthouse/backend/projects/v1/projects.proto"),
        root.join("lighthouse/backend/repo_accounts/v1/repo_accounts.proto"),
        root.join("lighthouse/backend/github_authorization/v1/github_authorization.proto"),
        root.join("lighthouse/backend/repo_account_registration/v1/repo_account_registration.proto"),
        root.join("lighthouse/backend/account_authorization/v1/account_authorization.proto"),
        root.join("lighthouse/backend/repository_discovery/v1/repository_discovery.proto"),
        root.join("lighthouse/backend/project_registration/v1/project_registration.proto"),
        root.join("lighthouse/backend/participation/v1/participation.proto"),
        root.join("lighthouse/backend/communications/v1/communications.proto"),
        root.join("lighthouse/backend/node_administration/v1/node_administration.proto"),
    ];
    tonic_prost_build::configure()
        .build_server(false)
        .compile_with_config(
            {
                let mut config = prost_build::Config::new();
                config.protoc_executable(compiler);
                config
            },
            &sources,
            &[root.to_path_buf(), include],
        )?;
    tauri_build::build();
    Ok(())
}
