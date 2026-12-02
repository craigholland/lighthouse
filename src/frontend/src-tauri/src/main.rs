#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[cfg(all(windows, test))]
mod owner_action;
#[cfg(all(windows, test))]
mod owner_transport;
#[cfg(all(windows, test))]
mod owner_webauthn;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .run(tauri::generate_context!())
        .expect("Lighthouse desktop shell failed");
}
