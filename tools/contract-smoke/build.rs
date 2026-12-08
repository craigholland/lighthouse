// Development-only contract generation from the same descriptor used by Python.
// No application process, endpoint, credentials or Agent context is started.
use prost::Message;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    println!("cargo:rerun-if-env-changed=LIGHTHOUSE_CONTRACT_DESCRIPTOR");
    let path = std::env::var("LIGHTHOUSE_CONTRACT_DESCRIPTOR")?;
    println!("cargo:rerun-if-changed={path}");
    let bytes = std::fs::read(path)?;
    let descriptor = prost_types::FileDescriptorSet::decode(bytes.as_slice())?;
    tonic_prost_build::configure()
        .build_transport(false)
        .compile_fds(descriptor)?;
    Ok(())
}
