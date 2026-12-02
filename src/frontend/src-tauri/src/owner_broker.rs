/*! Local Owner protocol. A typed result is the only outward-facing data. */
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use reqwest::{Method, StatusCode};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    path::{Path, PathBuf},
    sync::Mutex,
};
use uuid::Uuid;
use windows::{
    core::{w, PCWSTR},
    Win32::{
        Foundation::HWND,
        UI::WindowsAndMessaging::{MessageBoxW, IDYES, MB_DEFBUTTON2, MB_ICONQUESTION, MB_YESNO},
    },
};
use zeroize::Zeroizing;

use super::{
    owner_action::{
        uuid, Action, Confirmation, RegistryConfirmation, Request, Subject, Transition,
    },
    owner_transport::{OwnerTransport, Response, TransportError},
    owner_webauthn::assert_with_hello,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum BrokerError {
    Locked,
    Invalid,
    Unavailable,
    Cancelled,
    Unconfirmed,
}

impl From<TransportError> for BrokerError {
    fn from(value: TransportError) -> Self {
        match value {
            TransportError::TrustUnavailable => Self::Unavailable,
            TransportError::InvalidTarget => Self::Invalid,
            TransportError::Unconfirmed => Self::Unconfirmed,
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub(super) struct PublicResponse {
    status: u16,
    body: String,
    retry_after: Option<u32>,
}

#[derive(Default)]
struct State {
    generation: u64,
    bearer: Option<Zeroizing<String>>,
}

struct Lease {
    generation: u64,
    bearer: Zeroizing<String>,
}

#[derive(Deserialize)]
struct LoginProof {
    session_uid: Uuid,
    bearer: Zeroizing<String>,
}

#[derive(Deserialize)]
struct LoginChallenge {
    challenge_uid: Uuid,
    options: Value,
}

#[derive(Deserialize)]
struct FreshChallenge {
    options: Value,
}

#[derive(Serialize)]
struct Commitment<'a> {
    operation_uid: Uuid,
    method: &'a str,
    path: &'a str,
    body_digest: String,
}

impl<'a> Commitment<'a> {
    fn for_request(request: &'a Request) -> Result<Self, BrokerError> {
        let bytes = request.body.as_ref().ok_or(BrokerError::Invalid)?;
        Ok(Self {
            operation_uid: Uuid::new_v4(),
            method: request.method.as_str(),
            path: &request.path,
            body_digest: URL_SAFE_NO_PAD.encode(Sha256::digest(bytes)),
        })
    }
}

#[derive(Deserialize)]
struct Configuration {
    configured: bool,
    can_start: bool,
    message: String,
    csrf_token: String,
}

#[derive(Deserialize)]
struct Candidates {
    candidates: Vec<Candidate>,
}

#[derive(Deserialize)]
struct Candidate {
    candidate_id: String,
    login: String,
    repo_account_uid: Option<Uuid>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum SessionStatus {
    Locked,
    Authenticated,
}

pub(super) struct OwnerBroker {
    ca_path: PathBuf,
    state: Mutex<State>,
    ceremony: Mutex<()>,
}

impl OwnerBroker {
    pub fn new(ca_path: PathBuf) -> Self {
        Self {
            ca_path,
            state: Mutex::default(),
            ceremony: Mutex::default(),
        }
    }

    fn transport(&self) -> Result<OwnerTransport, BrokerError> {
        OwnerTransport::from_ca(&self.ca_path).map_err(Into::into)
    }

    /// Explicit authentication. Never invoke automatically on startup or after rejection.
    pub fn login(&self, window: HWND) -> Result<SessionStatus, BrokerError> {
        let _ceremony = self
            .ceremony
            .try_lock()
            .map_err(|_| BrokerError::Unavailable)?;
        let generation = {
            let state = self.state.lock().map_err(|_| BrokerError::Locked)?;
            if state.bearer.is_some() {
                return Err(BrokerError::Invalid);
            }
            state.generation
        };
        let client = self.transport()?;
        let challenge: LoginChallenge = owner_json(
            &client,
            Method::POST,
            "/api/owner/session/begin",
            Some(json!({})),
            None,
        )?;
        self.check_generation(generation, false)?;
        let proof =
            assert_with_hello(window, challenge.options).map_err(|_| BrokerError::Cancelled)?;
        self.check_generation(generation, false)?;
        let login: LoginProof = owner_json(
            &client,
            Method::POST,
            "/api/owner/session/finish",
            Some(json!({
                "challenge_uid": challenge.challenge_uid,
                "credential_id": proof.credential_id,
                "credential": proof.credential,
            })),
            None,
        )?;
        if login.session_uid.is_nil() || !canonical_token(&login.bearer) {
            return Err(BrokerError::Unavailable);
        }
        let mut state = self.state.lock().map_err(|_| BrokerError::Locked)?;
        if state.generation != generation || state.bearer.is_some() {
            drop(state);
            revoke(&self.ca_path, login.bearer);
            return Err(BrokerError::Locked);
        }
        state.bearer = Some(login.bearer);
        Ok(SessionStatus::Authenticated)
    }

    /// Native invalidation is synchronous, even while other work is waiting on I/O.
    pub fn lock_local(&self) -> Option<Zeroizing<String>> {
        let mut state = self.state.lock().ok()?;
        state.generation = state.generation.wrapping_add(1);
        state.bearer.take()
    }

    pub fn revoke_taken(&self, bearer: Zeroizing<String>) -> bool {
        revoke(&self.ca_path, bearer)
    }

    pub fn revoke_detached(&self) {
        if let Some(bearer) = self.lock_local() {
            self.revoke_later(bearer);
        }
    }

    fn revoke_later(&self, bearer: Zeroizing<String>) {
        let ca = self.ca_path.clone();
        let _ = std::thread::Builder::new().spawn(move || {
            revoke(&ca, bearer);
        });
    }

    pub fn local_status(&self) -> SessionStatus {
        self.state
            .lock()
            .ok()
            .filter(|state| state.bearer.is_some())
            .map_or(SessionStatus::Locked, |_| SessionStatus::Authenticated)
    }

    pub fn status(&self, active: bool) -> Result<SessionStatus, BrokerError> {
        let lease = match self.lease() {
            Ok(lease) => lease,
            Err(BrokerError::Locked) => return Ok(SessionStatus::Locked),
            Err(error) => return Err(error),
        };
        let (method, path, payload) = if active {
            (
                Method::POST,
                "/api/owner/session/keepalive",
                Some(json!({})),
            )
        } else {
            (Method::GET, "/api/owner/session", None)
        };
        let result = self.transport().and_then(|client| {
            owner_json::<Value>(&client, method, path, payload, Some(&lease.bearer))
        });
        if result.is_err() {
            if let Some(secret) = self.invalidate_current(&lease)? {
                self.revoke_later(secret);
            }
            return Ok(SessionStatus::Locked);
        }
        self.check_generation(lease.generation, true)?;
        Ok(SessionStatus::Authenticated)
    }

    pub fn action(&self, action: Action, window: HWND) -> Result<PublicResponse, BrokerError> {
        let request = action.into_request().map_err(|_| BrokerError::Invalid)?;
        let lease = self.lease()?;
        let client = self.transport()?;
        let result = self.send_action(&client, &lease, request, window);
        self.lease_result(&lease, result)
    }

    fn lease(&self) -> Result<Lease, BrokerError> {
        let state = self.state.lock().map_err(|_| BrokerError::Locked)?;
        Ok(Lease {
            generation: state.generation,
            bearer: state.bearer.clone().ok_or(BrokerError::Locked)?,
        })
    }

    fn check_generation(&self, generation: u64, authenticated: bool) -> Result<(), BrokerError> {
        let state = self.state.lock().map_err(|_| BrokerError::Locked)?;
        if state.generation != generation || state.bearer.is_some() != authenticated {
            return Err(BrokerError::Locked);
        }
        Ok(())
    }

    fn lease_result<T>(
        &self,
        lease: &Lease,
        result: Result<T, BrokerError>,
    ) -> Result<T, BrokerError> {
        if matches!(result, Err(BrokerError::Locked)) {
            let _ = self.invalidate_current(lease)?;
        }
        result
    }

    fn invalidate_current(&self, lease: &Lease) -> Result<Option<Zeroizing<String>>, BrokerError> {
        let mut state = self.state.lock().map_err(|_| BrokerError::Locked)?;
        if state.generation != lease.generation {
            return Ok(None);
        }
        state.generation = state.generation.wrapping_add(1);
        Ok(state.bearer.take())
    }

    fn send_action(
        &self,
        client: &OwnerTransport,
        lease: &Lease,
        request: Request,
        window: HWND,
    ) -> Result<PublicResponse, BrokerError> {
        self.check_generation(lease.generation, true)?;
        let config = configuration(client, &lease.bearer)?;
        if request.path == "/api/github/configuration" {
            self.check_generation(lease.generation, true)?;
            return Ok(PublicResponse {
                status: 200,
                body: json!({"configured": config.configured, "can_start": config.can_start, "message": config.message}).to_string(),
                retry_after: None,
            });
        }
        // Serialize privileged ceremonies without keeping the state mutex over UI or network I/O.
        let _ceremony = if request.confirmation.is_some() {
            Some(
                self.ceremony
                    .try_lock()
                    .map_err(|_| BrokerError::Unavailable)?,
            )
        } else {
            None
        };
        let operation = if let Some(ref target) = request.confirmation {
            let text = confirmation_text(client, lease, &config.csrf_token, target)?;
            self.check_generation(lease.generation, true)?;
            if !confirm(window, &text)? {
                return Err(BrokerError::Cancelled);
            }
            self.check_generation(lease.generation, true)?;
            Some(self.fresh(client, lease, &request, window)?)
        } else {
            None
        };
        self.check_generation(lease.generation, true)?;
        let response = client.send(
            request.method,
            &request.path,
            request.body,
            Some(&lease.bearer),
            Some(&config.csrf_token),
            operation.as_deref(),
        )?;
        self.check_generation(lease.generation, true)?;
        if response.status == StatusCode::UNAUTHORIZED {
            return Err(BrokerError::Locked);
        }
        Ok(PublicResponse {
            status: response.status.as_u16(),
            retry_after: response.retry_after,
            body: response.body,
        })
    }

    fn fresh(
        &self,
        client: &OwnerTransport,
        lease: &Lease,
        request: &Request,
        window: HWND,
    ) -> Result<String, BrokerError> {
        let bound = Commitment::for_request(request)?;
        let mut arguments = serde_json::to_value(&bound).map_err(|_| BrokerError::Invalid)?;
        let challenge: FreshChallenge = owner_json(
            client,
            Method::POST,
            "/api/owner/fresh/begin",
            Some(arguments.clone()),
            Some(&lease.bearer),
        )?;
        self.check_generation(lease.generation, true)?;
        let proof =
            assert_with_hello(window, challenge.options).map_err(|_| BrokerError::Cancelled)?;
        self.check_generation(lease.generation, true)?;
        arguments["credential_id"] = json!(proof.credential_id);
        arguments["credential"] = proof.credential;
        let result: Value = owner_json(
            client,
            Method::POST,
            "/api/owner/fresh/finish",
            Some(arguments),
            Some(&lease.bearer),
        )?;
        if result["status"] != "verified" {
            return Err(BrokerError::Unconfirmed);
        }
        Ok(bound.operation_uid.to_string())
    }
}

fn owner_json<T: for<'a> Deserialize<'a>>(
    client: &OwnerTransport,
    method: Method,
    path: &str,
    data: Option<Value>,
    bearer: Option<&str>,
) -> Result<T, BrokerError> {
    let bytes = data
        .map(|value| serde_json::to_vec(&value))
        .transpose()
        .map_err(|_| BrokerError::Invalid)?;
    let response = client.send(method, path, bytes, bearer, None, None)?;
    checked_json(response)
}

fn checked_json<T: for<'a> Deserialize<'a>>(response: Response) -> Result<T, BrokerError> {
    let body = Zeroizing::new(response.body);
    match response.status {
        StatusCode::UNAUTHORIZED => Err(BrokerError::Locked),
        StatusCode::SERVICE_UNAVAILABLE => Err(BrokerError::Unavailable),
        status if status.is_success() => {
            serde_json::from_str(&body).map_err(|_| BrokerError::Unconfirmed)
        }
        _ => Err(BrokerError::Unconfirmed),
    }
}

fn configuration(client: &OwnerTransport, bearer: &str) -> Result<Configuration, BrokerError> {
    let config: Configuration = owner_json(
        client,
        Method::GET,
        "/api/github/configuration",
        None,
        Some(bearer),
    )?;
    if !canonical_token(&config.csrf_token) {
        return Err(BrokerError::Unavailable);
    }
    Ok(config)
}

fn canonical_token(value: &str) -> bool {
    value.len() == 43
        && URL_SAFE_NO_PAD.decode(value).is_ok_and(|data| {
            let bytes = Zeroizing::new(data);
            bytes.len() == 32 && Zeroizing::new(URL_SAFE_NO_PAD.encode(&*bytes)).as_str() == value
        })
}

fn revoke(ca: &Path, bearer: Zeroizing<String>) -> bool {
    let Ok(client) = OwnerTransport::with_timeout(ca, std::time::Duration::from_secs(3)) else {
        return false;
    };
    let result: Result<Value, _> = owner_json(
        &client,
        Method::POST,
        "/api/owner/session/logout",
        Some(json!({
            "operation_uid": Uuid::new_v4(),
        })),
        Some(&bearer),
    );
    result.is_ok_and(|body| body["status"] == "revoked")
}

fn confirmation_text(
    client: &OwnerTransport,
    lease: &Lease,
    csrf: &str,
    target: &Confirmation,
) -> Result<String, BrokerError> {
    match target {
        Confirmation::Registry(target) => registry_confirm(client, lease, csrf, target),
        Confirmation::StartAuthorization => Ok("Start a new GitHub authorization grant for Lighthouse?".into()),
        Confirmation::SaveProject { account_uid, repository_id, name } => Ok(format!(
            "Save a Lighthouse project?\n\nProject: {}\nRepository ID: {repository_id}\nRepo Account UID: {account_uid}",
            native_display(name)?,
        )),
        Confirmation::SaveAccount { attempt, candidate_id, label } => {
            let response = client.send(Method::GET, &format!("/api/github/authorizations/{attempt}/candidates"),
                None, Some(&lease.bearer), Some(csrf), None)?;
            let options: Candidates = checked_json(response)?;
            let mut matches = options.candidates.iter().filter(|row| row.candidate_id == *candidate_id);
            let selected = matches.next().ok_or(BrokerError::Unconfirmed)?;
            if matches.next().is_some() { return Err(BrokerError::Unconfirmed); }
            let action = if selected.repo_account_uid.is_some() { "Reconnect" } else { "Save" };
            Ok(format!("{action} a GitHub Repo Account?\n\nGitHub login: {}\nLabel: {}",
                native_display(&selected.login)?, native_display(label)?,
            ))
        }
    }
}

/// Resolve existing Registry targets through the authenticated native transport.
fn registry_confirm(
    client: &OwnerTransport,
    lease: &Lease,
    csrf: &str,
    target: &RegistryConfirmation,
) -> Result<String, BrokerError> {
    let get = |path: String| -> Result<Value, BrokerError> {
        checked_json(client.send(
            Method::GET,
            &path,
            None,
            Some(&lease.bearer),
            Some(csrf),
            None,
        )?)
    };
    let display = |subject: Subject, uid: &str| -> Result<String, BrokerError> {
        let metadata = get(subject.path(uid))?;
        if metadata["uid"].as_str() != Some(uid) {
            return Err(BrokerError::Unconfirmed);
        }
        let name = metadata["name"].as_str().ok_or(BrokerError::Unconfirmed)?;
        Ok(format!(
            "{}: {} ({uid})",
            subject.label(),
            native_display(name)?
        ))
    };
    match target {
        RegistryConfirmation::Register {
            subject,
            name,
            parent,
        } => {
            let parent = if let Some(uid) = parent {
                format!("\n{}", display(Subject::Agent, uid)?)
            } else {
                String::new()
            };
            Ok(format!(
                "Register a Lighthouse {}?\n\nName: {}{parent}",
                subject.label(),
                native_display(name)?
            ))
        }
        RegistryConfirmation::Transition {
            subject,
            uid,
            transition,
        } => {
            let impact = match (subject, transition) {
                (Subject::Agent, Transition::Retire | Transition::Suspend) => {
                    "\nEligible child Runtimes will be suspended."
                }
                (Subject::Machine | Subject::Runtime, Transition::Retire) => {
                    "\nCurrent Machine associations will close."
                }
                _ => "",
            };
            Ok(format!(
                "Confirm {}?\n\n{}{impact}",
                transition.label(),
                display(*subject, uid)?
            ))
        }
        RegistryConfirmation::Association {
            runtime_uid,
            machine_uid,
            expected_uid,
        } => {
            let heading = match (machine_uid, expected_uid) {
                (None, _) => "Close this Machine association?",
                (Some(_), Some(_)) => "Reassign this Runtime to another Machine?",
                _ => "Associate this Runtime with a Machine?",
            };
            let current = get(format!(
                "{}/machine-associations",
                Subject::Runtime.path(runtime_uid)
            ))?;
            let rows = current.as_array().ok_or(BrokerError::Unconfirmed)?;
            let mut open = rows
                .iter()
                .filter(|item| item.get("ended_at").is_some_and(Value::is_null));
            let previous = open.next();
            if open.next().is_some()
                || previous.and_then(|row| row["uid"].as_str()) != expected_uid.as_deref()
            {
                return Err(BrokerError::Unconfirmed);
            }
            let previous = match previous {
                Some(row) => {
                    let uid = row["machine_uid"]
                        .as_str()
                        .ok_or(BrokerError::Unconfirmed)?;
                    format!(
                        "\nCurrent {}",
                        display(
                            Subject::Machine,
                            uuid(uid).map_err(|_| BrokerError::Unconfirmed)?
                        )?
                    )
                }
                None => String::new(),
            };
            let next = match machine_uid {
                Some(uid) => format!("\nDestination {}", display(Subject::Machine, uid)?),
                None => String::new(),
            };
            Ok(format!(
                "{heading}\n\n{}{previous}{next}",
                display(Subject::Runtime, runtime_uid)?
            ))
        }
    }
}

/// Reject control and bidi-format characters instead of displaying a changed target.
fn native_display(value: &str) -> Result<&str, BrokerError> {
    if value.chars().count() > 200 || value.chars().any(|c| {
        c.is_control() || matches!(c, '\u{061c}' | '\u{200e}' | '\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
    }) {
        Err(BrokerError::Invalid)
    } else {
        Ok(value)
    }
}

fn confirm(window: HWND, text: &str) -> Result<bool, BrokerError> {
    if window.0.is_null() {
        return Err(BrokerError::Invalid);
    }
    let text: Vec<u16> = text.encode_utf16().chain([0]).collect();
    // SAFETY: The owned, null-terminated text remains live until MessageBoxW returns.
    Ok(unsafe {
        MessageBoxW(
            Some(window),
            PCWSTR(text.as_ptr()),
            w!("Lighthouse Owner approval"),
            MB_YESNO | MB_DEFBUTTON2 | MB_ICONQUESTION,
        )
    } == IDYES)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn locked_or_replaced_session_rejects_old_lease_and_late_errors() {
        let broker = OwnerBroker::new(PathBuf::new());
        assert!(broker.lease().is_err());
        broker.state.lock().unwrap().bearer = Some(Zeroizing::new("test-owned token".into()));
        let old = broker.lease().unwrap();
        assert!(broker.lock_local().is_some());
        assert_eq!(
            broker.check_generation(old.generation, true),
            Err(BrokerError::Locked)
        );
        broker.state.lock().unwrap().bearer = Some(Zeroizing::new("new test-owned token".into()));
        assert!(broker
            .lease_result::<()>(&old, Err(BrokerError::Locked))
            .is_err());
        assert_eq!(broker.local_status(), SessionStatus::Authenticated);
    }

    #[test]
    fn body_digest_binds_original_bytes_not_reparsed_json() {
        let mut request = Action::StartAuthorization.into_request().unwrap();
        let first = Commitment::for_request(&request).unwrap().body_digest;
        request.body = Some(b"{ }".to_vec());
        let second = Commitment::for_request(&request).unwrap();
        assert_ne!(first, second.body_digest);
        assert_eq!(second.method, "POST");
        assert_eq!(second.path, "/api/github/authorizations");
    }

    #[test]
    fn native_confirmation_rejects_hidden_forged_lines() {
        assert_eq!(native_display("real target"), Ok("real target"));
        for text in [
            "example\nGitHub login: forged",
            "target\0other",
            "spoof\u{202e}text",
        ] {
            assert_eq!(native_display(text), Err(BrokerError::Invalid));
        }
    }
}
