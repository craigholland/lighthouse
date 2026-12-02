#[cfg(windows)]
#[path = "../owner_trust.rs"]
mod owner_trust;
// The private operator is intentionally a distinct Windows executable, not a Tauri command.
#[cfg(windows)]
#[path = "../operator_client.rs"]
mod operator_client;
#[cfg(windows)]
#[path = "../operator_host.rs"]
mod operator_host;
#[cfg(windows)]
#[path = "../operator_inventory.rs"]
mod operator_inventory;
#[cfg(windows)]
#[path = "../operator_webauthn.rs"]
mod operator_webauthn;
#[cfg(windows)]
#[path = "../operator_workflow.rs"]
mod operator_workflow;
#[cfg(windows)]
#[path = "../owner_transport.rs"]
mod owner_transport;
#[cfg(windows)]
#[path = "../owner_webauthn.rs"]
mod owner_webauthn;

#[cfg(windows)]
fn main() -> std::process::ExitCode {
    if std::env::args_os().count() != 1 {
        eprintln!("The private operator accepts no arguments.");
        return std::process::ExitCode::FAILURE;
    }
    match operator_workflow::operate() {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{}", error.public_message());
            std::process::ExitCode::FAILURE
        }
    }
}

#[cfg(not(windows))]
fn main() -> std::process::ExitCode {
    eprintln!("The private operator requires an elevated Windows console.");
    std::process::ExitCode::FAILURE
}
