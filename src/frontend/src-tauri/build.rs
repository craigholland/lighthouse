//! Generate the approved native gRPC contracts from the shared Protobuf sources.

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = std::path::Path::new("../../../proto");
    let compiler = protoc_bin_vendored::protoc_bin_path()?;
    let include = protoc_bin_vendored::include_path()?;
    let sources = [
        root.join("lighthouse/common/v1/node.proto"),
        root.join("lighthouse/backend/registry/v1/registry.proto"),
        root.join("lighthouse/backend/runtime_credentials/v1/runtime_credentials.proto"),
        root.join("lighthouse/common/v1/communication.proto"),
        root.join("lighthouse/backend/participation/v1/participation.proto"),
        root.join("lighthouse/backend/communications/v1/communications.proto"),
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
