/*! Pinned private-TLS transport for the local Windows Owner broker. */
use reqwest::{
    blocking::{Client, RequestBuilder},
    redirect::Policy,
    Certificate, Method, StatusCode, Url,
};
use std::{fs::File, io::Read, path::Path, time::Duration};

const BASE: &str = "https://127.0.0.1:8000";
const ORIGIN: &str = "https://tauri.localhost";
const MAX_CA: usize = 32 * 1024;
const MAX_RESPONSE: usize = 4 * 1024 * 1024;

#[derive(Debug, PartialEq, Eq)]
pub(super) enum TransportError {
    TrustUnavailable,
    InvalidTarget,
    Unconfirmed,
}

/// The body stays textual to preserve exact numeric wire values for existing parsers.
pub(super) struct Response {
    pub status: StatusCode,
    pub body: String,
    pub retry_after: Option<u32>,
}

pub(super) struct OwnerTransport(Client);

#[cfg(feature = "owner-operator")]
pub(super) enum OperatorStage {
    Begin,
    Register,
    Finish,
    Receipt,
    Abandon,
    RestorePrepare,
    RestoreStatus,
    TrustInventory,
}

#[cfg(feature = "owner-operator")]
impl OperatorStage {
    fn path(&self) -> &'static str {
        match self {
            Self::Begin => "/api/owner/operator/begin",
            Self::Register => "/api/owner/operator/register",
            Self::Finish => "/api/owner/operator/finish",
            Self::Receipt => "/api/owner/operator/receipt",
            Self::Abandon => "/api/owner/operator/abandon",
            Self::RestorePrepare => "/api/owner/operator/restore-prepare",
            Self::RestoreStatus => "/api/owner/operator/restore-status",
            Self::TrustInventory => "/api/owner/operator/runtime-trust-inventory",
        }
    }
}

impl OwnerTransport {
    /// Load only the operator-configured public CA. Never load machine roots or proxies.
    /// Construction, requests and drop belong to a native blocking worker.
    pub fn from_ca(path: &Path) -> Result<Self, TransportError> {
        Self::with_timeout(path, Duration::from_secs(75))
    }

    pub fn with_timeout(path: &Path, timeout: Duration) -> Result<Self, TransportError> {
        if !path.is_absolute() || super::owner_trust::verify_device_ca(path).is_err() {
            return Err(TransportError::TrustUnavailable);
        }
        let file = File::open(path).map_err(|_| TransportError::TrustUnavailable)?;
        if !file.metadata().is_ok_and(|entry| entry.is_file()) {
            return Err(TransportError::TrustUnavailable);
        }
        let bytes = read_bounded(file, MAX_CA).map_err(|_| TransportError::TrustUnavailable)?;
        let cert = Certificate::from_pem(&bytes).map_err(|_| TransportError::TrustUnavailable)?;
        let client = Client::builder()
            .tls_certs_only([cert])
            .no_proxy()
            .https_only(true)
            .redirect(Policy::none())
            .retry(reqwest::retry::never())
            .connect_timeout(Duration::from_secs(4))
            .timeout(timeout)
            .build()
            .map_err(|_| TransportError::TrustUnavailable)?;
        Ok(Self(client))
    }

    /// Only typed broker handlers use this private transport, not IPC callers.
    pub fn send(
        &self,
        method: Method,
        path: &str,
        body: Option<Vec<u8>>,
        bearer: Option<&str>,
        csrf: Option<&str>,
        operation: Option<&str>,
    ) -> Result<Response, TransportError> {
        let url = broker_destination(&method, path)?;
        let mut request = self.0.request(method, url).header("Origin", ORIGIN);
        if let Some(value) = bearer {
            request = request.bearer_auth(value);
        }
        if let Some(value) = csrf {
            request = request.header("X-Lighthouse-CSRF", value);
        }
        if let Some(value) = operation {
            request = request.header("X-Lighthouse-Operation", value);
        }
        if let Some(bytes) = body {
            request = request
                .header("Content-Type", "application/json")
                .body(bytes);
        }
        Self::response(request, MAX_RESPONSE)
    }

    #[cfg(feature = "owner-operator")]
    pub fn operator(
        &self,
        stage: OperatorStage,
        body: Vec<u8>,
        proof: &str,
    ) -> Result<Response, TransportError> {
        use reqwest::header::{HeaderValue, AUTHORIZATION};
        use zeroize::Zeroizing;
        if body.len() > 32_768
            || proof.len() != 43
            || !proof
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
        {
            return Err(TransportError::InvalidTarget);
        }
        let url = destination(stage.path())?;
        let raw = Zeroizing::new(format!("Lighthouse-Operator {proof}"));
        let mut header = HeaderValue::from_str(&raw).map_err(|_| TransportError::InvalidTarget)?;
        header.set_sensitive(true);
        // Deliberately no browser Origin, CSRF, cookie or ordinary Owner bearer.
        let request = self
            .0
            .post(url)
            .header(AUTHORIZATION, header)
            .header("Content-Type", "application/json")
            .body(body);
        let limit = if matches!(stage, OperatorStage::TrustInventory) {
            MAX_RESPONSE
        } else {
            32_768
        };
        Self::response(request, limit)
    }

    fn response(request: RequestBuilder, limit: usize) -> Result<Response, TransportError> {
        let response = request.send().map_err(|_| TransportError::Unconfirmed)?;
        let status = response.status();
        if status.is_redirection() {
            return Err(TransportError::Unconfirmed);
        }
        let retry_after = response
            .headers()
            .get("Retry-After")
            .and_then(|value| value.to_str().ok())
            .filter(|value| {
                !value.is_empty()
                    && value.len() <= 9
                    && value.as_bytes()[0] != b'0'
                    && value.bytes().all(|byte| byte.is_ascii_digit())
            })
            .and_then(|value| value.parse().ok());
        let bytes = read_bounded(response, limit)?;
        let body = String::from_utf8(bytes).map_err(|_| TransportError::Unconfirmed)?;
        Ok(Response {
            status,
            body,
            retry_after,
        })
    }
}

/// Permit a single canonical cursor only on four typed paged GET resources.
fn broker_destination(method: &Method, path: &str) -> Result<Url, TransportError> {
    let Some((base, query)) = path.split_once('?') else {
        return destination(path);
    };
    if method != Method::GET {
        return Err(TransportError::InvalidTarget);
    }
    let cursor = query
        .strip_prefix("before=")
        .ok_or(TransportError::InvalidTarget)?;
    let segments: Vec<_> = base.split('/').collect();
    let collection_uid = match segments.as_slice() {
        ["", "api", "runtimes", value, "integration-history" | "observations"]
        | ["", "api", "capability-manifests", value, "revisions"]
        | ["", "api", "capability-manifest-revisions", value, "verifications"] => *value,
        _ => return Err(TransportError::InvalidTarget),
    };
    for value in [collection_uid, cursor] {
        let parsed = uuid::Uuid::parse_str(value).map_err(|_| TransportError::InvalidTarget)?;
        if parsed.to_string() != value
            || parsed.get_version_num() != 4
            || parsed.get_variant() != uuid::Variant::RFC4122
        {
            return Err(TransportError::InvalidTarget);
        }
    }
    let mut url = destination(base)?;
    url.set_query(Some(query));
    Ok(url)
}

/// Reject alternative origins and paths that a URL parser could rewrite.
fn destination(path: &str) -> Result<Url, TransportError> {
    if !path.starts_with("/api/")
        || path.ends_with('/')
        || !path
            .bytes()
            .all(|byte| byte.is_ascii_alphanumeric() || matches!(byte, b'/' | b'-' | b'_'))
        || path.split('/').skip(1).any(str::is_empty)
    {
        return Err(TransportError::InvalidTarget);
    }
    let url = Url::parse(&format!("{BASE}{path}")).map_err(|_| TransportError::InvalidTarget)?;
    if url.scheme() != "https"
        || url.host_str() != Some("127.0.0.1")
        || url.port() != Some(8000)
        || url.path() != path
    {
        return Err(TransportError::InvalidTarget);
    }
    Ok(url)
}

fn read_bounded(source: impl Read, limit: usize) -> Result<Vec<u8>, TransportError> {
    let mut bytes = Vec::new();
    source
        .take((limit + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|_| TransportError::Unconfirmed)?;
    if bytes.len() > limit {
        return Err(TransportError::Unconfirmed);
    }
    Ok(bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_exact_history_get_accepts_the_canonical_cursor() {
        let id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
        let path = format!("/api/runtimes/{id}/observations?before={id}");
        assert!(broker_destination(&Method::GET, &path).is_ok());
        assert!(broker_destination(&Method::POST, &path).is_err());
        assert!(broker_destination(&Method::GET, &format!("{path}&other={id}")).is_err());
        assert!(
            broker_destination(&Method::GET, &path.replace("/observations", "/presence")).is_err()
        );
    }

    #[test]
    fn exact_tls_loopback_only() {
        assert_eq!(
            destination("/api/owner/session").unwrap().as_str(),
            "https://127.0.0.1:8000/api/owner/session"
        );
        for input in [
            "http://127.0.0.1:8000/api/projects",
            "https://127.0.0.1:8010/api/projects",
            "//host/api/projects",
            "/api/projects?redirect=elsewhere",
            "/api/../other",
            "/api/%2e%2e/other",
            "/api/other\\host",
            "/api//projects",
            "/api/projects/",
            "/api/owner/session#fragment",
            "/api/projects\n",
        ] {
            assert_eq!(destination(input), Err(TransportError::InvalidTarget));
        }
    }

    #[test]
    fn oversized_responses_never_return_a_partial_body() {
        assert_eq!(
            read_bounded(&b"five!"[..], 4),
            Err(TransportError::Unconfirmed)
        );
        assert_eq!(read_bounded(&b"four"[..], 4).unwrap(), b"four");
    }

    #[test]
    fn relative_ca_cannot_select_ambient_trust() {
        assert!(matches!(
            OwnerTransport::from_ca(Path::new("backend-ca.pem")),
            Err(TransportError::TrustUnavailable)
        ));
    }
}
