/*! Typed frontend operations and exact-byte administrative commitments. */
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
    fn get(path: String) -> Self {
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

    fn post(
        path: String,
        body: Value,
        confirmation: Option<Confirmation>,
    ) -> Result<Self, InvalidAction> {
        let bytes = serde_json::to_vec(&body).map_err(|_| InvalidAction)?;
        if bytes.len() > 4096 {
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

fn uuid(value: &str) -> Result<&str, InvalidAction> {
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

#[cfg(test)]
mod tests {
    use super::*;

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
