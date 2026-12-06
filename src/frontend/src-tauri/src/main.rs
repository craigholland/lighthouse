#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod credential_enrollment;
mod native_enrollment;
mod protected_save;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .invoke_handler(tauri::generate_handler![
            native_enrollment::registry_snapshot,
            native_enrollment::initialize_local_installation,
            native_enrollment::register_registry_agent,
            native_enrollment::register_registry_runtime,
            native_enrollment::enroll_runtime_credential,
        ])
        .run(tauri::generate_context!())
        .expect("Lighthouse desktop shell failed");
}
