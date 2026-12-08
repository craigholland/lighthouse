#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod conversation_contracts;
mod desktop_contracts;
mod native_desktop;
mod node_contracts;
mod native_node_administration;
mod native_communications;
mod credential_enrollment;
mod native_backend;
mod native_enrollment;
mod protected_save;

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(native_communications::ConversationWatch::default())
        .invoke_handler(tauri::generate_handler![
            native_desktop::list_projects,
            native_desktop::get_project,
            native_desktop::list_repo_accounts,
            native_desktop::get_repo_account,
            native_desktop::get_github_configuration,
            native_desktop::start_github_authorization,
            native_desktop::get_github_authorization,
            native_desktop::poll_github_authorization,
            native_desktop::cancel_github_authorization,
            native_desktop::get_github_candidates,
            native_desktop::refresh_github_candidates,
            native_desktop::register_repo_account,
            native_desktop::check_repo_account_authorization,
            native_desktop::discover_repositories,
            native_desktop::register_project,
            native_enrollment::registry_snapshot,
            native_node_administration::get_node_status,
            native_node_administration::set_node_mode,
            native_node_administration::get_runtime_observations,
            native_enrollment::initialize_local_installation,
            native_enrollment::register_registry_agent,
            native_enrollment::register_registry_runtime,
            native_enrollment::enroll_runtime_credential,
            native_enrollment::suspend_runtime,
            native_enrollment::reactivate_runtime,
            native_enrollment::retire_runtime,
            native_enrollment::revoke_runtime_credential,
            native_communications::get_project_lifecycle,
            native_communications::deactivate_project,
            native_communications::reactivate_project,
            native_communications::release_project_role,
            native_communications::replace_project_role,
            native_communications::create_project_role,
            native_communications::assign_project_role,
            native_communications::get_project_participation,
            native_communications::get_project_changes,
            native_communications::watch_project_conversation,
            native_communications::stop_project_conversation_watch,
            native_communications::prepare_project_message,
            native_communications::submit_project_message,
            native_communications::get_project_conversation,
            native_communications::mark_project_message_read,
            native_communications::request_project_message_retry,
        ])
        .run(tauri::generate_context!())
        .expect("Lighthouse desktop shell failed");
}
