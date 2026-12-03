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
    enrollment_clipboard::{self, ClipboardMarker},
    owner_action::{
        uuid, Action, Confirmation, RegistryConfirmation, Request, Subject, Transition,
    },
    owner_transport::{OwnerTransport, Response, TransportError},
    owner_webauthn::assert_with_hello,
    runtime_owner_action::{uid as runtime_uid, EnrollmentTarget},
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
    enrollment: Option<(Uuid, Zeroizing<String>)>,
    clipboard: Option<ClipboardMarker>,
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

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct IssuedEnrollment {
    uid: String,
    runtime_uid: String,
    machine_uid: String,
    machine_certificate_uid: String,
    association_uid: Option<String>,
    transition_uid: Option<String>,
    expires_at: String,
    credential: Zeroizing<String>,
}

impl IssuedEnrollment {
    fn checked(&self, target: &EnrollmentTarget, transition: bool) -> Result<(), BrokerError> {
        runtime_uid(&self.uid).map_err(|_| BrokerError::Unconfirmed)?;
        if let Some(value) = &self.transition_uid {
            runtime_uid(value).map_err(|_| BrokerError::Unconfirmed)?;
        }
        let expiry = enrollment_expiry(&self.expires_at)?;
        let now = time::OffsetDateTime::now_utc();
        if self.runtime_uid != target.runtime_uid
            || self.machine_uid != target.machine_uid
            || self.machine_certificate_uid != target.machine_certificate_uid
            || self.association_uid != target.association_uid
            || self.transition_uid.is_some() != transition
            || !canonical_token(&self.credential)
            || expiry <= now
            || expiry > now + time::Duration::minutes(16)
        {
            return Err(BrokerError::Unconfirmed);
        }
        Ok(())
    }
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
        state.enrollment = None;
        let clipboard = state.clipboard.take();
        let bearer = state.bearer.take();
        drop(state);
        if let Some(marker) = clipboard {
            marker.clear();
        }
        bearer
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
        state.enrollment = None;
        let clipboard = state.clipboard.take();
        let bearer = state.bearer.take();
        drop(state);
        if let Some(marker) = clipboard {
            marker.clear();
        }
        Ok(bearer)
    }

    fn send_action(
        &self,
        client: &OwnerTransport,
        lease: &Lease,
        mut request: Request,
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
        if let Some(Confirmation::RuntimeReplacement { uid }) = &request.confirmation {
            let receipt: Value = checked_json(client.send(
                Method::GET,
                &format!("/api/runtime-authentication-operations/{uid}"),
                None,
                Some(&lease.bearer),
                Some(&config.csrf_token),
                None,
            )?)?;
            let (proposal, details) = replacement_proposal(uid, receipt)?;
            request = Request::post(
                request.path,
                proposal,
                Some(Confirmation::RuntimeChange {
                    label: "Authorize this exact execution to replace the current Runtime Session?",
                    details,
                }),
            )
            .map_err(|_| BrokerError::Invalid)?;
        }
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
        let transmitted = client.send(
            request.method,
            &request.path,
            request.body,
            Some(&lease.bearer),
            Some(&config.csrf_token),
            operation.as_deref(),
        );
        let response = match transmitted {
            Err(TransportError::Unconfirmed) => {
                self.check_generation(lease.generation, true)?;
                if let (Some(Confirmation::Pass4Change { receipt, .. }), Some(uid)) =
                    (&request.confirmation, &operation)
                {
                    return Ok(PublicResponse { status:503, retry_after:None,
                        body:json!({"code":"owner_operation_unconfirmed","operation_uid":uid,"receipt_kind":receipt}).to_string() });
                }
                return Err(BrokerError::Unconfirmed);
            }
            other => other?,
        };
        if let Some(Confirmation::RuntimeEnrollment {
            ref target,
            transition,
            ..
        }) = request.confirmation
        {
            return self.present_enrollment(lease, response, window, target, transition);
        }
        self.check_generation(lease.generation, true)?;
        if response.status == StatusCode::SERVICE_UNAVAILABLE {
            if let (Some(Confirmation::Pass4Change { receipt, .. }), Some(uid)) =
                (&request.confirmation, &operation)
            {
                return Ok(PublicResponse { status:503, retry_after:response.retry_after,
                    body:json!({"code":"owner_operation_unconfirmed","operation_uid":uid,"receipt_kind":receipt}).to_string() });
            }
        }
        if response.status == StatusCode::UNAUTHORIZED {
            return Err(BrokerError::Locked);
        }
        Ok(PublicResponse {
            status: response.status.as_u16(),
            retry_after: response.retry_after,
            body: response.body,
        })
    }

    fn present_enrollment(
        &self,
        lease: &Lease,
        response: Response,
        window: HWND,
        target: &EnrollmentTarget,
        transition: bool,
    ) -> Result<PublicResponse, BrokerError> {
        // Never expose any response body, including a failed or stale response, to the WebView.
        let raw = Zeroizing::new(response.body);
        self.check_generation(lease.generation, true)?;
        if response.status == StatusCode::UNAUTHORIZED {
            return Err(BrokerError::Locked);
        }
        if response.status != StatusCode::OK {
            return Err(BrokerError::Unconfirmed);
        }
        let issued: IssuedEnrollment =
            serde_json::from_str(&raw).map_err(|_| BrokerError::Unconfirmed)?;
        drop(raw);
        issued.checked(target, transition)?;
        let slot = Uuid::new_v4();
        {
            let mut state = self.state.lock().map_err(|_| BrokerError::Locked)?;
            if state.generation != lease.generation || state.bearer.is_none() {
                return Err(BrokerError::Locked);
            }
            state.enrollment = Some((slot, issued.credential));
        }
        // No plaintext in the dialog: Windows' standard dialog-copy gesture copies only this metadata.
        let prompt = format!("Copy the one-time Runtime credential now?\n\nRuntime: {}\nMachine: {}\nAuthorization: {}\nExpires: {}\n\nThe credential cannot be retrieved later. Windows clipboard history and cloud sync are excluded where supported. Other local software could still read the clipboard.",
            issued.runtime_uid,issued.machine_uid,issued.uid,issued.expires_at);
        let selected = confirm(window, &prompt);
        let clipboard_state = {
            let mut state = self.state.lock().map_err(|_| BrokerError::Locked)?;
            if state.generation != lease.generation || state.bearer.is_none() {
                return Err(BrokerError::Locked);
            }
            let (_, secret) = state
                .enrollment
                .take()
                .filter(|(id, _)| *id == slot)
                .ok_or(BrokerError::Locked)?;
            if enrollment_expiry(&issued.expires_at)? <= time::OffsetDateTime::now_utc() {
                "expired"
            } else if selected? {
                match enrollment_clipboard::copy(window, &secret) {
                    Ok(marker) => {
                        state.clipboard = Some(marker);
                        if std::thread::Builder::new()
                            .spawn(move || {
                                std::thread::sleep(std::time::Duration::from_secs(30));
                                marker.clear();
                            })
                            .is_err()
                        {
                            marker.clear();
                            state.clipboard = None;
                            "failed"
                        } else {
                            "copied"
                        }
                    }
                    Err(()) => "failed",
                }
            } else {
                "discarded"
            }
        };
        Ok(PublicResponse {status:200,retry_after:None,
            body:json!({"uid":issued.uid,"runtime_uid":issued.runtime_uid,"machine_uid":issued.machine_uid,
                "machine_certificate_uid":issued.machine_certificate_uid,"association_uid":issued.association_uid,
                "expires_at":issued.expires_at,"transition_uid":issued.transition_uid,
                "clipboard_status":clipboard_state}).to_string()})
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
        Confirmation::RuntimeReplacement{..} => Err(BrokerError::Unconfirmed),
        Confirmation::RuntimeChange{label,details} | Confirmation::Pass4Change{label,details,..} => {
            let values = details.iter().map(|value|native_display_size(value,512)).collect::<Result<Vec<_>,_>>()?;
            Ok(format!("{label}\n\n{}",values.join("\n")))
        },
        Confirmation::RuntimeEnrollment{target,transition,details} => {
            let runtime: Value = checked_json(client.send(Method::GET,&format!("/api/runtimes/{}",target.runtime_uid),
                None,Some(&lease.bearer),Some(csrf),None)?)?;
            let machine: Value = checked_json(client.send(Method::GET,&format!("/api/machines/{}",target.machine_uid),
                None,Some(&lease.bearer),Some(csrf),None)?)?;
            let runtime_name = runtime["name"].as_str().ok_or(BrokerError::Unconfirmed)?;
            let machine_name = machine["name"].as_str().ok_or(BrokerError::Unconfirmed)?;
            if runtime["uid"] != target.runtime_uid || machine["uid"] != target.machine_uid {
                return Err(BrokerError::Unconfirmed);
            }
            let prompt = if *transition {"Prepare this Runtime key transition and issue a one-time candidate credential?"}
                         else {"Issue a one-time Runtime enrollment credential?"};
            let details = details.iter().map(|value|native_display_size(value,512)).collect::<Result<Vec<_>,_>>()?;
            Ok(format!("{prompt}\n\nRuntime: {} ({})\nMachine: {} ({})\nCertificate: {}\nSource association: {}\n{}",
                native_display(runtime_name)?,target.runtime_uid,native_display(machine_name)?,
                target.machine_uid,target.machine_certificate_uid,target.association_uid.as_deref().unwrap_or("none"),
                details.join("\n")))
        },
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
fn replacement_proposal(uid: &str, item: Value) -> Result<(Value, Vec<String>), BrokerError> {
    // Only the operation identity came from the WebView. Read exact numeric fences natively.
    if item["uid"] != uid
        || item["purpose"] != "session_replace"
        || item["verified_at"].is_null()
        || !item["outcome"].is_null()
        || !item["approval_expires_at"].is_null()
    {
        return Err(BrokerError::Unconfirmed);
    }
    let proposal = &item["proposal"];
    let before = proposal["expected_fence"]["counter"]
        .as_u64()
        .ok_or(BrokerError::Unconfirmed)?;
    let after = proposal["proposed_fence"]["counter"]
        .as_u64()
        .ok_or(BrokerError::Unconfirmed)?;
    let epoch = item["authority_epoch"]
        .as_u64()
        .ok_or(BrokerError::Unconfirmed)?;
    if before.checked_add(1) != Some(after)
        || proposal["expected_fence"]["authority_epoch"] != epoch
        || proposal["proposed_fence"]["authority_epoch"] != epoch
    {
        return Err(BrokerError::Unconfirmed);
    }
    let public_uid = |row: &Value, name: &str| -> Result<String, BrokerError> {
        let value = row[name].as_str().ok_or(BrokerError::Unconfirmed)?;
        runtime_uid(value)
            .map(str::to_owned)
            .map_err(|_| BrokerError::Unconfirmed)
    };
    let previous = public_uid(proposal, "expected_session_uid")?;
    let result = public_uid(proposal, "proposed_session_uid")?;
    let runtime = public_uid(&item, "runtime_uid")?;
    let deadline = proposal["expected_session_lease_expires_at"]
        .as_str()
        .ok_or(BrokerError::Unconfirmed)?;
    enrollment_expiry(deadline)?;
    let exact = json!({"expected_session_uid":previous,"expected_session_lease_expires_at":deadline,
        "expected_fence":{"authority_epoch":epoch,"counter":before},
        "proposed_session_uid":result,"proposed_fence":{"authority_epoch":epoch,"counter":after}});
    Ok((
        exact,
        vec![
            format!("Runtime: {runtime}"),
            format!("Operation: {uid}"),
            format!("Current Session: {previous}"),
            format!("Proposed Session: {result}"),
            format!("Lease observed through: {deadline}"),
            format!("Epoch {epoch}, fence {before} to {after}"),
        ],
    ))
}

fn enrollment_expiry(value: &str) -> Result<time::OffsetDateTime, BrokerError> {
    time::OffsetDateTime::parse(value, &time::format_description::well_known::Rfc3339)
        .map_err(|_| BrokerError::Unconfirmed)
}

fn native_display(value: &str) -> Result<&str, BrokerError> {
    native_display_size(value, 200)
}

fn native_display_size(value: &str, limit: usize) -> Result<&str, BrokerError> {
    if value.chars().count() > limit || value.chars().any(|c| {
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
    fn replacement_proposal_preserves_values_above_javascript_safe_integer() {
        let (uid, runtime, previous, next) = (
            Uuid::new_v4(),
            Uuid::new_v4(),
            Uuid::new_v4(),
            Uuid::new_v4(),
        );
        let before = (1u64 << 53) + 1;
        let item = json!({"uid":uid,"runtime_uid":runtime,"purpose":"session_replace",
            "verified_at":"2026-12-02T00:00:00Z","outcome":null,"approval_expires_at":null,"authority_epoch":9,
            "proposal":{"expected_session_uid":previous,"expected_session_lease_expires_at":"2026-12-02T00:00:25Z",
                "proposed_session_uid":next,"expected_fence":{"authority_epoch":9,"counter":before},
                "proposed_fence":{"authority_epoch":9,"counter":before+1}}});
        let (proposal, summary) = replacement_proposal(&uid.to_string(), item.clone()).unwrap();
        assert_eq!(proposal["expected_fence"]["counter"].as_u64(), Some(before));
        assert!(summary.last().unwrap().contains(&before.to_string()));
        assert!(replacement_proposal(&Uuid::new_v4().to_string(), item).is_err());
    }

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
