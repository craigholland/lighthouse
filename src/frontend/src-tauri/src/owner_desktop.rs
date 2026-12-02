/*! Packaged main-WebView command boundary and Windows session notifications. */

use super::{
    owner_action::Action,
    owner_broker::{BrokerError, OwnerBroker, PublicResponse, SessionStatus},
};
use std::{ffi::OsString, os::windows::ffi::OsStringExt, path::PathBuf, sync::Arc};
use tauri::{AppHandle, Emitter, Manager, RunEvent, State, Url, WebviewWindow};
use windows::Win32::{
    Foundation::{HWND, LPARAM, LRESULT, WPARAM},
    System::{
        Com::CoTaskMemFree,
        RemoteDesktop::{
            WTSRegisterSessionNotification, WTSUnRegisterSessionNotification,
            NOTIFY_FOR_THIS_SESSION,
        },
    },
    UI::{
        Shell::{
            DefSubclassProc, FOLDERID_ProgramData, RemoveWindowSubclass, SHGetKnownFolderPath,
            SetWindowSubclass, KF_FLAG_DEFAULT,
        },
        WindowsAndMessaging::{
            PBT_APMSUSPEND, WM_NCDESTROY, WM_POWERBROADCAST, WM_WTSSESSION_CHANGE,
            WTS_SESSION_LOCK, WTS_SESSION_LOGOFF,
        },
    },
};

const LOCK_EVENT: &str = "lighthouse-owner-locked";

fn packaged(url: &Url) -> bool {
    url.scheme() == "https"
        && url.host_str() == Some("tauri.localhost")
        && url.port().is_none()
        && url.username().is_empty()
        && url.password().is_none()
}

fn command_window(window: &WebviewWindow) -> Result<usize, BrokerError> {
    if window.label() != "main" || !window.url().is_ok_and(|url| packaged(&url)) {
        return Err(BrokerError::Invalid);
    }
    window
        .hwnd()
        .map(|handle| handle.0 as usize)
        .map_err(|_| BrokerError::Unavailable)
}

fn hwnd(raw: usize) -> HWND {
    HWND(raw as *mut core::ffi::c_void)
}

#[tauri::command]
async fn owner_login(
    window: WebviewWindow,
    broker: State<'_, Arc<OwnerBroker>>,
) -> Result<SessionStatus, BrokerError> {
    let handle = command_window(&window)?;
    let broker = Arc::clone(&broker);
    worker(move || broker.login(hwnd(handle))).await
}

#[tauri::command]
async fn owner_status(
    window: WebviewWindow,
    broker: State<'_, Arc<OwnerBroker>>,
) -> Result<SessionStatus, BrokerError> {
    command_window(&window)?;
    let broker = Arc::clone(&broker);
    worker(move || broker.status(false)).await
}

#[tauri::command]
async fn owner_activity(
    window: WebviewWindow,
    broker: State<'_, Arc<OwnerBroker>>,
) -> Result<SessionStatus, BrokerError> {
    command_window(&window)?;
    if !window.is_focused().unwrap_or(false) {
        return Ok(broker.local_status());
    }
    let broker = Arc::clone(&broker);
    worker(move || broker.status(true)).await
}

#[tauri::command]
async fn owner_logout(
    window: WebviewWindow,
    broker: State<'_, Arc<OwnerBroker>>,
) -> Result<bool, BrokerError> {
    command_window(&window)?;
    let broker = Arc::clone(&broker);
    let bearer = broker.lock_local();
    worker(move || Ok(bearer.is_none_or(|value| broker.revoke_taken(value)))).await
}

#[tauri::command]
async fn owner_action(
    window: WebviewWindow,
    broker: State<'_, Arc<OwnerBroker>>,
    action: Action,
) -> Result<PublicResponse, BrokerError> {
    let handle = command_window(&window)?;
    let broker = Arc::clone(&broker);
    worker(move || broker.action(action, hwnd(handle))).await
}

async fn worker<T: Send + 'static>(
    operation: impl FnOnce() -> Result<T, BrokerError> + Send + 'static,
) -> Result<T, BrokerError> {
    tauri::async_runtime::spawn_blocking(operation)
        .await
        .map_err(|_| BrokerError::Unconfirmed)?
}

/// System-resolved ProgramData; never from a WebView, argument or user override.
fn protected_ca() -> Result<PathBuf, BrokerError> {
    // SAFETY: On success the shell supplies a NUL-terminated, COM-allocated string.
    let raw = unsafe { SHGetKnownFolderPath(&FOLDERID_ProgramData, KF_FLAG_DEFAULT, None) }
        .map_err(|_| BrokerError::Unavailable)?;
    if raw.0.is_null() {
        return Err(BrokerError::Unavailable);
    }
    let base = PathBuf::from(OsString::from_wide(unsafe { raw.as_wide() }));
    unsafe { CoTaskMemFree(Some(raw.0.cast())) };
    if !base.is_absolute() {
        return Err(BrokerError::Unavailable);
    }
    Ok(base
        .join("Lighthouse")
        .join("owner-control")
        .join("backend-ca.pem"))
}

struct Notifications {
    app: AppHandle,
    broker: Arc<OwnerBroker>,
}

impl Notifications {
    fn install(window: &WebviewWindow, broker: Arc<OwnerBroker>) -> windows::core::Result<()> {
        let raw = window.hwnd().map_err(|_| {
            windows::core::Error::from_hresult(windows::core::HRESULT(0x80004005u32 as i32))
        })?;
        let window_handle = hwnd(raw.0 as usize);
        let context = Box::into_raw(Box::new(Self {
            app: window.app_handle().clone(),
            broker,
        }));
        // SAFETY: The main UI thread owns subclass registration and the boxed context.
        unsafe {
            if !SetWindowSubclass(window_handle, Some(session_message), 1, context as usize)
                .as_bool()
            {
                drop(Box::from_raw(context));
                return Err(windows::core::Error::from_hresult(windows::core::HRESULT(
                    0x80004005u32 as i32,
                )));
            }
            WTSRegisterSessionNotification(window_handle, NOTIFY_FOR_THIS_SESSION)?;
        }
        Ok(())
    }
}

unsafe extern "system" fn session_message(
    window: HWND,
    message: u32,
    wparam: WPARAM,
    lparam: LPARAM,
    _id: usize,
    context: usize,
) -> LRESULT {
    if message == WM_NCDESTROY {
        let _ = WTSUnRegisterSessionNotification(window);
        let _ = RemoveWindowSubclass(window, Some(session_message), 1);
        drop(Box::from_raw(context as *mut Notifications));
    } else if locks_session(message, wparam.0) {
        let state = &*(context as *const Notifications);
        state.broker.revoke_detached();
        let _ = state.app.emit_to("main", LOCK_EVENT, ());
    }
    DefSubclassProc(window, message, wparam, lparam)
}

fn locks_session(message: u32, code: usize) -> bool {
    (message == WM_WTSSESSION_CHANGE
        && matches!(code as u32, WTS_SESSION_LOCK | WTS_SESSION_LOGOFF))
        || (message == WM_POWERBROADCAST && code == PBT_APMSUSPEND as usize)
}

pub(super) fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri::plugin::Builder::<tauri::Wry>::new("owner-navigation")
                .on_navigation(|webview, url| {
                    webview.label() == "main"
                        && (packaged(url)
                            || (cfg!(debug_assertions)
                                && url.scheme() == "http"
                                && url.host_str() == Some("127.0.0.1")
                                && url.port() == Some(1420)))
                })
                .build(),
        )
        .setup(|app| {
            let window = app
                .get_webview_window("main")
                .ok_or("Missing Lighthouse main window")?;
            let ca = protected_ca().map_err(|_| "Owner trust configuration is unavailable")?;
            let broker = Arc::new(OwnerBroker::new(ca));
            Notifications::install(&window, Arc::clone(&broker))
                .map_err(|_| "Windows lock notifications are unavailable")?;
            app.manage(broker);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            owner_login,
            owner_status,
            owner_activity,
            owner_logout,
            owner_action
        ])
        .build(tauri::generate_context!())
        .expect("Lighthouse desktop shell failed to initialize");
    let mut exiting = false;
    app.run(move |app, event| {
        if let RunEvent::ExitRequested { api, code, .. } = event {
            if exiting {
                if code.is_none() {
                    api.prevent_exit();
                }
                return;
            }
            let broker = Arc::clone(&app.state::<Arc<OwnerBroker>>());
            // Invalidate even a pending sign-in before allowing any further exit handling.
            if let Some(bearer) = broker.lock_local() {
                exiting = true;
                api.prevent_exit();
                let app = app.clone();
                tauri::async_runtime::spawn_blocking(move || {
                    broker.revoke_taken(bearer);
                    app.exit(0);
                });
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_https_application_origin() {
        for url in [
            "http://tauri.localhost/",
            "https://tauri.localhost:1420/",
            "https://other@tauri.localhost/",
            "https://tauri.localhost.example/",
            "https://127.0.0.1:8000/",
        ] {
            assert!(!packaged(&Url::parse(url).unwrap()));
        }
        assert!(packaged(&Url::parse("https://tauri.localhost/").unwrap()));
    }

    #[test]
    fn never_unlock_on_os_unlock_or_resume() {
        assert!(locks_session(
            WM_WTSSESSION_CHANGE,
            WTS_SESSION_LOCK as usize
        ));
        assert!(locks_session(
            WM_WTSSESSION_CHANGE,
            WTS_SESSION_LOGOFF as usize
        ));
        assert!(locks_session(WM_POWERBROADCAST, PBT_APMSUSPEND as usize));
        assert!(!locks_session(WM_WTSSESSION_CHANGE, 8));
        assert!(!locks_session(WM_POWERBROADCAST, 7));
    }
}
