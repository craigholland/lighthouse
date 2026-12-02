#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(windows)]
mod enrollment_clipboard;
#[cfg(windows)]
mod owner_action;
#[cfg(windows)]
mod owner_broker;
#[cfg(windows)]
mod owner_desktop;
#[cfg(windows)]
mod owner_transport;
#[cfg(windows)]
mod owner_trust;
#[cfg(windows)]
mod owner_webauthn;
#[cfg(windows)]
mod runtime_owner_action;

#[cfg(windows)]
fn main() {
    owner_desktop::run();
}

#[cfg(not(windows))]
fn main() {
    // No non-Windows platform authentication, development fallback or arbitrary IPC.
    eprintln!("Lighthouse Owner sign-in requires the Windows desktop application.");
}
