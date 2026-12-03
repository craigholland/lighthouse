/*! Typed frontend operations and exact-byte administrative commitments. */
use super::runtime_owner_action::{EnrollmentTarget, RuntimeAction};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use reqwest::Method;
use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Debug, PartialEq, Eq)]
pub(super) struct InvalidAction;

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub(super) enum Action {
    Configuration,
    Registry {
        request: RegistryAction,
    },
    Runtime {
        request: RuntimeAction,
    },
    ListProjects,
    GetProject {
        uid: String,
    },
    ListAccounts,
    GetAccount {
        uid: String,
    },
    StartAuthorization,
    AuthorizationStatus {
        attempt: String,
    },
    PollAuthorization {
        attempt: String,
    },
    CancelAuthorization {
        attempt: String,
    },
    ListCandidates {
        attempt: String,
    },
    RefreshCandidates {
        attempt: String,
    },
    SaveAccount {
        attempt: String,
        candidate_id: String,
        label: String,
    },
    CheckAuthorization {
        uid: String,
    },
    ListRepositories {
        uid: String,
    },
    SaveProject {
        repo_account_uid: String,
        github_repository_id: String,
        name: String,
        description: String,
    },
}

pub(super) enum Confirmation {
    Registry(RegistryConfirmation),
    RuntimeEnrollment {
        target: EnrollmentTarget,
        transition: bool,
        details: Vec<String>,
    },
    RuntimeReplacement {
        uid: String,
    },
    Pass4Change {
        label: &'static str,
        details: Vec<String>,
        receipt: &'static str,
    },
    RuntimeChange {
        label: &'static str,
        details: Vec<String>,
    },
    StartAuthorization,
    SaveAccount {
        attempt: String,
        candidate_id: String,
        label: String,
    },
    SaveProject {
        account_uid: String,
        repository_id: String,
        name: String,
    },
}

pub(super) struct Request {
    pub method: Method,
    pub path: String,
    pub body: Option<Vec<u8>>,
    pub confirmation: Option<Confirmation>,
}

impl Action {
    /// No origin, arbitrary path, headers or verb can come from the WebView.
    pub fn into_request(self) -> Result<Request, InvalidAction> {
        match self {
            Self::Registry { request } => request.request(),
            Self::Runtime { request } => request.request(),
            Self::Configuration => Ok(Request::get("/api/github/configuration".into())),
            Self::ListProjects => Ok(Request::get("/api/projects".into())),
            Self::GetProject { uid } => Ok(Request::get(format!("/api/projects/{}", uuid(&uid)?))),
            Self::ListAccounts => Ok(Request::get("/api/repo-accounts".into())),
            Self::GetAccount { uid } => Ok(Request::get(account(&uid)?)),
            Self::StartAuthorization => Request::post(
                "/api/github/authorizations".into(),
                json!({}),
                Some(Confirmation::StartAuthorization),
            ),
            Self::AuthorizationStatus { attempt } => Ok(Request::get(authorization(&attempt)?)),
            Self::PollAuthorization { attempt } => {
                Request::workflow(format!("{}/poll", authorization(&attempt)?))
            }
            Self::CancelAuthorization { attempt } => {
                Request::workflow(format!("{}/cancel", authorization(&attempt)?))
            }
            Self::ListCandidates { attempt } => Ok(Request::get(format!(
                "{}/candidates",
                authorization(&attempt)?
            ))),
            Self::RefreshCandidates { attempt } => {
                Request::workflow(format!("{}/candidates/refresh", authorization(&attempt)?))
            }
            Self::SaveAccount {
                attempt,
                candidate_id,
                label,
            } => {
                let path = format!("{}/registration", authorization(&attempt)?);
                token(&candidate_id, 24)?;
                Request::post(
                    path,
                    json!({"candidate_id": candidate_id, "label": label}),
                    Some(Confirmation::SaveAccount {
                        attempt,
                        candidate_id,
                        label,
                    }),
                )
            }
            Self::CheckAuthorization { uid } => {
                Request::workflow(format!("{}/authorization/check", account(&uid)?))
            }
            Self::ListRepositories { uid } => {
                Request::workflow(format!("{}/repositories", account(&uid)?))
            }
            Self::SaveProject {
                repo_account_uid,
                github_repository_id,
                name,
                description,
            } => {
                uuid(&repo_account_uid)?;
                if !github_repository_id
                    .parse::<i64>()
                    .is_ok_and(|id| id > 0 && id.to_string() == github_repository_id)
                {
                    return Err(InvalidAction);
                }
                Request::post(
                    "/api/projects".into(),
                    json!({
                        "repo_account_uid": repo_account_uid, "github_repository_id": github_repository_id,
                        "name": name, "description": description,
                    }),
                    Some(Confirmation::SaveProject {
                        account_uid: repo_account_uid,
                        repository_id: github_repository_id,
                        name,
                    }),
                )
            }
        }
    }
}

impl Request {
    pub(super) fn get(path: String) -> Self {
        Self {
            method: Method::GET,
            path,
            body: None,
            confirmation: None,
        }
    }

    fn workflow(path: String) -> Result<Self, InvalidAction> {
        Self::post(path, json!({}), None)
    }

    pub(super) fn post(
        path: String,
        body: Value,
        confirmation: Option<Confirmation>,
    ) -> Result<Self, InvalidAction> {
        let bytes = serde_json::to_vec(&body).map_err(|_| InvalidAction)?;
        let limit = if path
            .strip_prefix("/api/machines/")
            .and_then(|v| v.strip_suffix("/certificates"))
            .is_some_and(|id| super::runtime_owner_action::uid(id).is_ok())
            || ["/api/agents/", "/api/runtimes/"].iter().any(|prefix| {
                path.strip_prefix(prefix)
                    .and_then(|v| v.strip_suffix("/capability-manifest"))
                    .is_some_and(|id| super::runtime_owner_action::uid(id).is_ok())
            }) {
            32768
        } else {
            4096
        };
        if bytes.len() > limit {
            return Err(InvalidAction);
        }
        Ok(Self {
            method: Method::POST,
            path,
            body: Some(bytes),
            confirmation,
        })
    }
}

pub(super) fn uuid(value: &str) -> Result<&str, InvalidAction> {
    if value.len() != 36
        || value == "00000000-0000-0000-0000-000000000000"
        || !value.bytes().enumerate().all(|(index, byte)| {
            if matches!(index, 8 | 13 | 18 | 23) {
                byte == b'-'
            } else {
                byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte)
            }
        })
    {
        return Err(InvalidAction);
    }
    Ok(value)
}

fn token(value: &str, byte_count: usize) -> Result<(), InvalidAction> {
    if value.len() != (byte_count * 8).div_ceil(6) {
        return Err(InvalidAction);
    }
    let bytes = URL_SAFE_NO_PAD.decode(value).map_err(|_| InvalidAction)?;
    if bytes.len() != byte_count || URL_SAFE_NO_PAD.encode(bytes) != value {
        return Err(InvalidAction);
    }
    Ok(())
}

fn authorization(attempt: &str) -> Result<String, InvalidAction> {
    token(attempt, 32)?;
    Ok(format!("/api/github/authorizations/{attempt}"))
}

fn account(uid: &str) -> Result<String, InvalidAction> {
    Ok(format!("/api/repo-accounts/{}", uuid(uid)?))
}

/// Exact Registry target, with no data-supplied URL, method or label.
#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum Subject {
    Agent,
    Runtime,
    Machine,
}

impl Subject {
    pub fn label(self) -> &'static str {
        match self {
            Self::Agent => "Agent",
            Self::Runtime => "Runtime",
            Self::Machine => "Machine",
        }
    }
    pub fn path(self, uid: &str) -> String {
        let collection = match self {
            Self::Agent => "agents",
            Self::Runtime => "runtimes",
            Self::Machine => "machines",
        };
        format!("/api/{collection}/{uid}")
    }
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum Transition {
    Suspend,
    Reactivate,
    Retire,
}

impl Transition {
    pub fn label(self) -> &'static str {
        match self {
            Self::Suspend => "suspend",
            Self::Reactivate => "reactivate",
            Self::Retire => "retire",
        }
    }
}

#[derive(Deserialize)]
#[serde(tag = "action", rename_all = "snake_case", deny_unknown_fields)]
pub(super) enum RegistryAction {
    ListAgents {},
    ListMachines {},
    Detail {
        subject: Subject,
        uid: String,
    },
    ListRuntimes {
        agent_uid: String,
    },
    History {
        runtime_uid: String,
    },
    MachineHistory {
        machine_uid: String,
    },
    RegisterAgent {
        name: String,
        description: String,
    },
    RegisterRuntime {
        agent_uid: String,
        name: String,
        description: String,
    },
    RegisterMachine {
        name: String,
        description: String,
        operating_system: String,
    },
    Transition {
        subject: Subject,
        uid: String,
        transition: Transition,
    },
    Associate {
        runtime_uid: String,
        machine_uid: String,
        expected_uid: Option<String>,
    },
    Close {
        runtime_uid: String,
        expected_uid: String,
    },
}

pub(super) enum RegistryConfirmation {
    Register {
        subject: Subject,
        name: String,
        parent: Option<String>,
    },
    Transition {
        subject: Subject,
        uid: String,
        transition: Transition,
    },
    Association {
        runtime_uid: String,
        machine_uid: Option<String>,
        expected_uid: Option<String>,
    },
}

impl RegistryAction {
    fn request(self) -> Result<Request, InvalidAction> {
        match self {
            Self::ListAgents {} => Ok(Request::get("/api/agents".into())),
            Self::ListMachines {} => Ok(Request::get("/api/machines".into())),
            Self::Detail { subject, uid } => Ok(Request::get(subject.path(uuid(&uid)?))),
            Self::ListRuntimes { agent_uid } => Ok(Request::get(format!(
                "{}/runtimes",
                Subject::Agent.path(uuid(&agent_uid)?)
            ))),
            Self::History { runtime_uid } => Ok(Request::get(format!(
                "{}/machine-associations",
                Subject::Runtime.path(uuid(&runtime_uid)?)
            ))),
            Self::MachineHistory { machine_uid } => Ok(Request::get(format!(
                "{}/machine-associations",
                Subject::Machine.path(uuid(&machine_uid)?),
            ))),
            Self::RegisterAgent { name, description } => Request::post(
                "/api/agents".into(),
                json!({"name":name,"description":description}),
                Some(Confirmation::Registry(RegistryConfirmation::Register {
                    subject: Subject::Agent,
                    name,
                    parent: None,
                })),
            ),
            Self::RegisterRuntime {
                agent_uid,
                name,
                description,
            } => Request::post(
                format!("{}/runtimes", Subject::Agent.path(uuid(&agent_uid)?)),
                json!({"name":name,"description":description}),
                Some(Confirmation::Registry(RegistryConfirmation::Register {
                    subject: Subject::Runtime,
                    name,
                    parent: Some(agent_uid),
                })),
            ),
            Self::RegisterMachine {
                name,
                description,
                operating_system,
            } => Request::post(
                "/api/machines".into(),
                json!({"name":name,"description":description,"operating_system":operating_system}),
                Some(Confirmation::Registry(RegistryConfirmation::Register {
                    subject: Subject::Machine,
                    name,
                    parent: None,
                })),
            ),
            Self::Transition {
                subject,
                uid,
                transition,
            } => Request::post(
                format!("{}/{}", subject.path(uuid(&uid)?), transition.label()),
                json!({}),
                Some(Confirmation::Registry(RegistryConfirmation::Transition {
                    subject,
                    uid,
                    transition,
                })),
            ),
            Self::Associate {
                runtime_uid,
                machine_uid,
                expected_uid,
            } => {
                let path = format!(
                    "{}/machine-associations",
                    Subject::Runtime.path(uuid(&runtime_uid)?)
                );
                uuid(&machine_uid)?;
                if let Some(ref id) = expected_uid {
                    uuid(id)?;
                }
                Request::post(
                    path,
                    json!({"machine_uid":machine_uid,"expected_uid":expected_uid}),
                    Some(Confirmation::Registry(RegistryConfirmation::Association {
                        runtime_uid,
                        machine_uid: Some(machine_uid),
                        expected_uid,
                    })),
                )
            }
            Self::Close {
                runtime_uid,
                expected_uid,
            } => {
                let path = format!(
                    "{}/machine-associations/close",
                    Subject::Runtime.path(uuid(&runtime_uid)?)
                );
                uuid(&expected_uid)?;
                Request::post(
                    path,
                    json!({"expected_uid":expected_uid}),
                    Some(Confirmation::Registry(RegistryConfirmation::Association {
                        runtime_uid,
                        machine_uid: None,
                        expected_uid: Some(expected_uid),
                    })),
                )
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_association_binds_both_identities_and_known_prior_interval() {
        let runtime = "11111111-2222-4333-8444-555555555555";
        let machine = "22222222-2222-4333-8444-555555555555";
        let previous = "33333333-2222-4333-8444-555555555555";
        let request = serde_json::from_value::<Action>(json!({
            "kind":"registry","request":{"action":"associate","runtime_uid":runtime,
                "machine_uid":machine,"expected_uid":previous}
        }))
        .unwrap()
        .into_request()
        .unwrap();
        assert_eq!(request.method, Method::POST);
        assert_eq!(
            request.path,
            format!("/api/runtimes/{runtime}/machine-associations")
        );
        assert_eq!(
            serde_json::from_slice::<Value>(&request.body.unwrap()).unwrap(),
            json!({"machine_uid":machine,"expected_uid":previous})
        );
        assert!(
            matches!(request.confirmation, Some(Confirmation::Registry(RegistryConfirmation::Association {
            runtime_uid, machine_uid:Some(machine_uid), expected_uid:Some(expected_uid)
        })) if runtime_uid==runtime && machine_uid==machine && expected_uid==previous)
        );
    }

    #[test]
    fn machine_history_is_one_read_only_route_with_no_confirmation() {
        let machine = "22222222-2222-4333-8444-555555555555";
        let request = RegistryAction::MachineHistory {
            machine_uid: machine.into(),
        }
        .request()
        .unwrap();
        assert_eq!(request.method, Method::GET);
        assert_eq!(
            request.path,
            format!("/api/machines/{machine}/machine-associations")
        );
        assert!(request.body.is_none());
        assert!(request.confirmation.is_none());
    }

    #[test]
    fn registry_never_accepts_activation_paths_or_extra_action_fields() {
        for request in [
            json!({"action":"transition","subject":"runtime","uid":"any","transition":"activate"}),
            json!({"action":"list_agents","path":"/api/owner/session"}),
            json!({"action":"detail","subject":"owner","uid":"any"}),
        ] {
            assert!(
                serde_json::from_value::<Action>(json!({"kind":"registry","request":request}))
                    .is_err()
            );
        }
        assert!(RegistryAction::History {
            runtime_uid: "../bad".into()
        }
        .request()
        .is_err());
        assert!(RegistryAction::Close {
            runtime_uid: "11111111-2222-4333-8444-555555555555".into(),
            expected_uid: "00000000-0000-0000-0000-000000000000".into(),
        }
        .request()
        .is_err());
    }

    #[test]
    fn no_arbitrary_paths_or_injected_segments() {
        assert!(serde_json::from_value::<Action>(
            json!({"kind": "get_project", "uid": "x", "url": "https://example.com/"})
        )
        .is_err());
        assert!(Action::GetProject {
            uid: "../owner/session".into()
        }
        .into_request()
        .is_err());
        assert!(Action::CancelAuthorization {
            attempt: "/abc?foo".into()
        }
        .into_request()
        .is_err());
        assert!(serde_json::from_value::<Action>(json!({"kind": "owner_session_finish"})).is_err());
    }

    #[test]
    fn serialized_body_keeps_exact_numeric_identity_and_known_write_type() {
        let uid = "11111111-2222-4333-8444-555555555555";
        let request = Action::SaveProject {
            repo_account_uid: uid.into(),
            github_repository_id: "9223372036854775807".into(),
            name: "A project".into(),
            description: "details".into(),
        }
        .into_request()
        .unwrap();
        assert_eq!(request.path, "/api/projects");
        assert_eq!(request.method, Method::POST);
        assert_eq!(
            serde_json::from_slice::<Value>(&request.body.unwrap()).unwrap()
                ["github_repository_id"],
            "9223372036854775807"
        );
        assert!(
            matches!(request.confirmation, Some(Confirmation::SaveProject { account_uid, repository_id, name })
            if account_uid == uid && repository_id == "9223372036854775807" && name == "A project")
        );
    }

    #[test]
    fn zero_and_overflow_ids_and_oversize_bodies_are_rejected() {
        for id in ["0", "01", "9223372036854775808", "+1"] {
            assert!(Action::SaveProject {
                repo_account_uid: "11111111-2222-4333-8444-555555555555".into(),
                github_repository_id: id.into(),
                name: "Project".into(),
                description: "".into(),
            }
            .into_request()
            .is_err());
        }
        assert!(
            Request::post("/api/projects".into(), json!({"x": "a".repeat(4096)}), None).is_err()
        );
    }
}
