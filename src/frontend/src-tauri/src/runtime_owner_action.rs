//! Finite Runtime and Machine intents for the trusted native broker.

use super::owner_action::{uuid, Confirmation, InvalidAction, Request};
use base64::{engine::general_purpose::STANDARD, Engine as _};
use serde::{Deserialize, Serialize};
use serde_json::json;
use sha2::{Digest, Sha256};

#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct EnrollmentTarget {
    pub runtime_uid: String,
    pub machine_uid: String,
    pub machine_certificate_uid: String,
    pub association_uid: Option<String>,
}

#[derive(Clone, Copy, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(super) enum TransitionKind {
    Rotate,
    Migrate,
    ForceMigrate,
}
impl TransitionKind {
    fn wire(self) -> &'static str {
        match self {
            Self::Rotate => "rotate",
            Self::Migrate => "migrate",
            Self::ForceMigrate => "force_migrate",
        }
    }
}
#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum KeyState {
    Active,
    Revoked,
}
impl KeyState {
    fn wire(&self) -> &'static str {
        match self {
            Self::Active => "active",
            Self::Revoked => "revoked",
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TransitionPlan {
    pub target: EnrollmentTarget,
    pub kind: TransitionKind,
    pub source_key_uid: Option<String>,
    pub source_key_state: Option<KeyState>,
    pub source_association_open: Option<bool>,
    pub reason: String,
}

#[derive(Clone, Copy, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub(super) enum PublicClaimKind {
    Integration,
    Agent,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum PublicClaimSource {
    Owner,
    Adapter,
    Agent,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ManifestClaim {
    name: String,
    kind: PublicClaimKind,
    description: String,
    source_kind: PublicClaimSource,
    implementation_source: String,
    sample_uid: Option<String>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct ManifestDocument {
    version: u8,
    claims: Vec<ManifestClaim>,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum CapabilitySubject {
    Agent,
    Runtime,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct IntegrationSelection {
    adapter_id: String,
    adapter_version: String,
    protocol_profile_digest: String,
    configuration_fingerprint: String,
    environment_uid: String,
    context_id: String,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum ParticipationChoice {
    Normal,
    Draining,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum ReportProfile {
    ManifestStructureV1,
    AdapterConformanceV1,
    EnvironmentSnapshotV1,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum ReportOutcome {
    Passed,
    Failed,
    Unsupported,
    Inconclusive,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum DigestSource {
    Measured,
    Supplied,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct VerificationReport {
    capability: String,
    claim_kind: PublicClaimKind,
    profile: ReportProfile,
    criterion: String,
    criterion_version: String,
    criterion_digest: String,
    outcome: ReportOutcome,
    implementation_source: String,
    reference: String,
    evidence_digest: String,
    digest_source: DigestSource,
    evidence_run_uid: String,
    producer: String,
    verifier: String,
    tested_at: String,
    factors: std::collections::BTreeMap<String, Option<String>>,
}

fn confirmation(
    label: &'static str,
    details: Vec<String>,
    receipt: &'static str,
) -> Option<Confirmation> {
    Some(Confirmation::Pass4Change {
        label,
        details,
        receipt,
    })
}

fn optional_uid(value: &Option<String>) -> Result<(), InvalidAction> {
    if let Some(value) = value {
        uid(value)?;
    }
    Ok(())
}

fn public_text(value: &str, max: usize) -> bool {
    !value.is_empty() && value.chars().count() <= max && !value.chars().any(char::is_control)
}

fn json_string<T: Serialize>(value: T) -> Result<String, InvalidAction> {
    Ok(serde_json::to_value(value)
        .map_err(|_| InvalidAction)?
        .as_str()
        .ok_or(InvalidAction)?
        .to_owned())
}
#[derive(Deserialize)]
#[serde(tag = "action", rename_all = "snake_case", deny_unknown_fields)]
pub(super) enum RuntimeAction {
    ChangeParticipation {
        runtime_uid: String,
        expected_version: String,
        mode: ParticipationChoice,
    },
    PublishManifest {
        subject: CapabilitySubject,
        subject_uid: String,
        expected_revision_uid: Option<String>,
        expected_high_water: String,
        document: ManifestDocument,
    },
    AcceptVerification {
        revision_uid: String,
        expected_verification_uid: Option<String>,
        report: VerificationReport,
    },
    WithdrawVerification {
        revision_uid: String,
        expected_verification_uid: String,
        reason: String,
    },

    Authentication {
        runtime_uid: String,
    },
    Presence {
        runtime_uid: String,
    },
    Integration {
        runtime_uid: String,
    },
    BindIntegration {
        runtime_uid: String,
        expected_integration_uid: Option<String>,
        selection: IntegrationSelection,
    },
    IntegrationReceipt {
        operation_uid: String,
    },
    IntegrationHistory {
        runtime_uid: String,
        before: Option<String>,
    },
    Observations {
        runtime_uid: String,
        before: Option<String>,
    },
    Participation {
        runtime_uid: String,
    },
    AgentManifest {
        agent_uid: String,
    },
    RuntimeManifest {
        runtime_uid: String,
    },
    ManifestRevisions {
        manifest_uid: String,
        before: Option<String>,
    },
    Verifications {
        revision_uid: String,
        before: Option<String>,
    },
    ManifestReceipt {
        operation_uid: String,
    },
    VerificationReceipt {
        operation_uid: String,
    },
    Certificates {
        machine_uid: String,
    },
    Certificate {
        uid: String,
    },
    Operation {
        uid: String,
    },
    Transition {
        uid: String,
    },
    Issue {
        target: EnrollmentTarget,
    },
    PrepareTransition {
        plan: TransitionPlan,
    },
    RegisterCertificate {
        machine_uid: String,
        certificate_chain: String,
    },
    ActivateCertificate {
        uid: String,
    },
    RevokeCertificate {
        uid: String,
    },
    ConfirmRevocation {
        uid: String,
        fingerprint: String,
        observed_at: String,
    },
    RevokeAuthorization {
        uid: String,
    },
    RevokeKey {
        uid: String,
    },
    ApproveReplacement {
        uid: String,
    },
    ActivateTransition {
        uid: String,
    },
    CancelTransition {
        uid: String,
    },
}

impl RuntimeAction {
    pub fn request(self) -> Result<Request, InvalidAction> {
        let path = match self {
            Self::ChangeParticipation { runtime_uid, expected_version, mode } => {
                let target = uid(&runtime_uid)?;
                let version = counter(&expected_version)?;
                let mode_text = json_string(mode)?;
                return Request::post(format!("/api/runtimes/{target}/participation-mode"),
                    json!({"expected_version":version,"mode":mode}),
                    confirmation("Set this Runtime's participation mode?",vec![
                        format!("Runtime UUID: {target}"), format!("Current version: {version}"),
                        format!("Requested mode: {mode_text}"),
                    ],"participation"));
            }
            Self::PublishManifest { subject, subject_uid, expected_revision_uid, expected_high_water, document } => {
                let target = uid(&subject_uid)?;
                optional_uid(&expected_revision_uid)?;
                let ordinal = counter(&expected_high_water)?;
                if expected_revision_uid.is_none() != (ordinal==0) || document.version!=1 || document.claims.len()>16 {
                    return Err(InvalidAction);
                }
                if document.claims.iter().any(|claim| !public_text(&claim.name,64)
                    || !public_text(&claim.description,240) || !public_text(&claim.implementation_source,128)
                    || optional_uid(&claim.sample_uid).is_err()) { return Err(InvalidAction); }
                let value = serde_json::to_value(&document).map_err(|_| InvalidAction)?;
                let bytes = serde_json::to_vec(&value).map_err(|_| InvalidAction)?;
                let digest: String = Sha256::digest(bytes).iter().map(|byte| format!("{byte:02x}")).collect();
                let (collection, scope) = match subject { CapabilitySubject::Agent => ("agents","Agent"), CapabilitySubject::Runtime => ("runtimes","Runtime") };
                let kinds = document.claims.iter().filter(|claim| claim.kind == PublicClaimKind::Agent).count();
                return Request::post(format!("/api/{collection}/{target}/capability-manifest"),
                    json!({"expected_revision_uid":expected_revision_uid,"expected_high_water":ordinal,
                        "document":value,"document_digest":digest}),
                    confirmation("Publish this exact capability declaration?",vec![
                        format!("{scope} UUID: {target}"), format!("Current ordinal: {ordinal}"),
                        format!("Expected revision: {}", expected_revision_uid.as_deref().unwrap_or("None")),
                        format!("Claims: {kinds} Agent, {} integration",document.claims.len()-kinds),
                        format!("Document SHA-256: {digest}"),
                    ],"manifest"));
            }
            Self::AcceptVerification { revision_uid, expected_verification_uid, report } => {
                let revision = uid(&revision_uid)?;
                optional_uid(&expected_verification_uid)?;
                uid(&report.evidence_run_uid)?;
                if !fingerprint_bytes(&report.criterion_digest) || !fingerprint_bytes(&report.evidence_digest)
                    || !public_text(&report.capability,64) || !public_text(&report.criterion,64) || !public_text(&report.criterion_version,96)
                    || !public_text(&report.reference,128) || report.factors.len()>24 { return Err(InvalidAction); }
                let scope_bytes = serde_json::to_vec(&report.factors).map_err(|_| InvalidAction)?;
                let scope_digest: String = Sha256::digest(scope_bytes).iter().map(|byte| format!("{byte:02x}")).collect();
                let details = vec![format!("Revision UUID: {revision}"),
                    format!("Claim: {} ({})",report.capability,json_string(report.claim_kind)?),
                    format!("Profile: {} · Reported factors SHA-256: {scope_digest}",json_string(report.profile)?),
                    format!("Criterion: {} {} · {}",report.criterion,report.criterion_version,report.criterion_digest),
                    format!("Evidence SHA-256: {}",report.evidence_digest),
                    format!("Recorded outcome: {}",json_string(report.outcome)?),
                    format!("Evidence reference: {}",report.reference),
                    format!("Previous result: {}",expected_verification_uid.as_deref().unwrap_or("None"))];
                return Request::post(format!("/api/capability-manifest-revisions/{revision}/verifications"),
                    json!({"expected_verification_uid":expected_verification_uid,"report":report}),
                    confirmation("Accept this exact capability result as Owner?",details,"verification"));
            }
            Self::WithdrawVerification { revision_uid, expected_verification_uid, reason } => {
                let revision = uid(&revision_uid)?;
                let result = uid(&expected_verification_uid)?;
                if !public_text(&reason,240) { return Err(InvalidAction); }
                return Request::post(format!("/api/capability-manifest-revisions/{revision}/verifications/withdrawal"),
                    json!({"expected_verification_uid":result,"reason":reason}),
                    confirmation("Withdraw Owner acceptance without deleting the evidence?",vec![
                        format!("Revision UUID: {revision}"), format!("Result UUID: {result}"), format!("Reason: {reason}"),
                    ],"verification"));
            }

            Self::Authentication { runtime_uid } => format!("/api/runtimes/{}/authentication",uid(&runtime_uid)?),
            Self::Presence { runtime_uid } => format!("/api/runtimes/{}/presence",uid(&runtime_uid)?),
            Self::Integration { runtime_uid } => format!("/api/runtimes/{}/integration",uid(&runtime_uid)?),
            Self::IntegrationReceipt { operation_uid } => format!("/api/runtime-integration-operations/{}",uid(&operation_uid)?),
            Self::BindIntegration { runtime_uid, expected_integration_uid, selection } => {
                let runtime = uid(&runtime_uid)?;
                optional_uid(&expected_integration_uid)?;
                uid(&selection.environment_uid)?;
                if !fingerprint_bytes(&selection.protocol_profile_digest) || !fingerprint_bytes(&selection.configuration_fingerprint)
                    || !public_text(&selection.adapter_id,96) || !public_text(&selection.adapter_version,96)
                    || !public_text(&selection.context_id,256) || selection.context_id.len()>256
                    || selection.adapter_id.len()>96 || selection.adapter_version.len()>96 { return Err(InvalidAction); }
                let details = vec![format!("Runtime UUID: {runtime}"),
                    format!("Prior integration: {}", expected_integration_uid.as_deref().unwrap_or("None")),
                    format!("Adapter: {} {}",selection.adapter_id,selection.adapter_version),
                    format!("Environment UUID: {}",selection.environment_uid),
                    format!("Context: {}",selection.context_id),
                    format!("Protocol SHA-256: {}",selection.protocol_profile_digest),
                    format!("Configuration SHA-256: {}",selection.configuration_fingerprint)];
                return Request::post(format!("/api/runtimes/{runtime}/integration"),
                    json!({"expected_integration_uid":expected_integration_uid,"selection":selection}),
                    confirmation("Bind this exact Runtime integration and invalidate the previous Session?",details,"integration"));
            }
            Self::IntegrationHistory { runtime_uid, before } =>
                page(format!("/api/runtimes/{}/integration-history",uid(&runtime_uid)?), before)?,
            Self::Observations { runtime_uid, before } =>
                page(format!("/api/runtimes/{}/observations",uid(&runtime_uid)?), before)?,
            Self::Participation { runtime_uid } => format!("/api/runtimes/{}/participation-mode",uid(&runtime_uid)?),
            Self::AgentManifest { agent_uid } => format!("/api/agents/{}/capability-manifest",uid(&agent_uid)?),
            Self::RuntimeManifest { runtime_uid } => format!("/api/runtimes/{}/capability-manifest",uid(&runtime_uid)?),
            Self::ManifestRevisions { manifest_uid, before } =>
                page(format!("/api/capability-manifests/{}/revisions",uid(&manifest_uid)?), before)?,
            Self::Verifications { revision_uid, before } =>
                page(format!("/api/capability-manifest-revisions/{}/verifications",uid(&revision_uid)?), before)?,
            Self::ManifestReceipt { operation_uid } => format!("/api/capability-manifest-operations/{}",uid(&operation_uid)?),
            Self::VerificationReceipt { operation_uid } => format!("/api/capability-verification-operations/{}",uid(&operation_uid)?),
            Self::Certificates { machine_uid } => format!("/api/machines/{}/certificates",uid(&machine_uid)?),
            Self::Certificate { uid: value } => format!("/api/machine-certificates/{}",uid(&value)?),
            Self::Operation { uid: value } => format!("/api/runtime-authentication-operations/{}",uid(&value)?),
            Self::Transition { uid: value } => format!("/api/runtime-key-transitions/{}",uid(&value)?),
            Self::Issue { target } => {
                target.check()?;
                if target.association_uid.is_none() { return Err(InvalidAction); }
                let path = format!("/api/runtimes/{}/enrollment-authorizations",target.runtime_uid);
                let body = json!({"runtime_uid":target.runtime_uid,"machine_uid":target.machine_uid,
                    "machine_certificate_uid":target.machine_certificate_uid,"association_uid":target.association_uid});
                return Request::post(path,body,Some(Confirmation::RuntimeEnrollment {
                    target,transition:false,details:vec![],
                }));
            }
            Self::PrepareTransition { plan } => return plan.request(),
            Self::RegisterCertificate { machine_uid,certificate_chain } => {
                let machine = uid(&machine_uid)?;
                if certificate_chain.is_empty() || certificate_chain.len()>32768 || !certificate_chain.is_ascii()
                    || !certificate_chain.starts_with("-----BEGIN CERTIFICATE-----")
                    || certificate_chain.contains("PRIVATE KEY") { return Err(InvalidAction); }
                let fingerprint = submitted_leaf_fingerprint(&certificate_chain)?;
                return Request::post(format!("/api/machines/{machine}/certificates"),
                    json!({"certificate_chain":certificate_chain}),
                    Some(Confirmation::RuntimeChange {
                        label:"Register this public certificate chain for the selected Machine?",
                        details:vec![format!("Machine UUID: {machine}"), format!("Submitted leaf SHA-256: {fingerprint}")],
                    }));
            }
            Self::ActivateCertificate { uid: value } => return step("machine-certificates",&value,"activate","Activate the witnessed Machine certificate?"),
            Self::RevokeCertificate { uid: value } => return step("machine-certificates",&value,"revoke","Revoke application authority for this Machine certificate? This does not change Caddy."),
            Self::ConfirmRevocation { uid: value,fingerprint,observed_at } => {
                let leaf = uid(&value)?;
                if !fingerprint_bytes(&fingerprint) || observed_at.len()>64
                    || time::OffsetDateTime::parse(&observed_at,&time::format_description::well_known::Rfc3339).is_err() {
                    return Err(InvalidAction);
                }
                return Request::post(format!("/api/machine-certificates/{leaf}/revocation-confirmations"),
                    json!({"fingerprint":fingerprint,"observed_at":observed_at,"result":"fresh_tls_connection_rejected"}),
                    Some(Confirmation::RuntimeChange {
                        label:"Record your observation that a fresh TLS connection using this exact revoked leaf was rejected?",
                        details:vec![leaf.to_string(),fingerprint,observed_at],
                    }));
            }
            Self::RevokeAuthorization { uid: value } => return step("enrollment-authorizations",&value,"revoke","Revoke this one-time enrollment authorization?"),
            Self::RevokeKey { uid: value } => return step("runtime-authentication-keys",&value,"revoke","Revoke this Runtime authentication key and its dependent authority?"),
            Self::ApproveReplacement { uid: value } => {
                let operation = uid(&value)?;
                return Request::post(format!("/api/runtime-authentication-operations/{operation}/authorize-replacement"),
                    json!({}),Some(Confirmation::RuntimeReplacement{uid:value}));
            }
            Self::ActivateTransition { uid: value } => return step("runtime-key-transitions",&value,"activate","Activate this proven Runtime transition and invalidate the old authority?"),
            Self::CancelTransition { uid: value } => return step("runtime-key-transitions",&value,"cancel","Cancel this pending Runtime transition and revoke its candidate key?"),
        };
        Ok(Request::get(path))
    }
}

impl EnrollmentTarget {
    fn check(&self) -> Result<(), InvalidAction> {
        uid(&self.runtime_uid)?;
        uid(&self.machine_uid)?;
        uid(&self.machine_certificate_uid)?;
        if let Some(value) = &self.association_uid {
            uid(value)?;
        }
        Ok(())
    }
}

impl TransitionPlan {
    fn request(self) -> Result<Request, InvalidAction> {
        self.target.check()?;
        if let Some(key) = &self.source_key_uid {
            uid(key)?;
        }
        if self.source_key_uid.is_some() != self.source_key_state.is_some()
            || self.target.association_uid.is_some() != self.source_association_open.is_some()
            || self.reason.is_empty()
            || self.reason.trim() != self.reason
            || self.reason.chars().count() > 512
            || self.reason.chars().any(char::is_control)
            || (self.kind != TransitionKind::ForceMigrate
                && (!matches!(self.source_key_state, Some(KeyState::Active))
                    || self.source_association_open != Some(true)))
        {
            return Err(InvalidAction);
        }
        let key_state = self.source_key_state.as_ref().map(KeyState::wire);
        let path = format!("/api/runtimes/{}/key-transitions", self.target.runtime_uid);
        let body = json!({"runtime_uid":self.target.runtime_uid,"kind":self.kind.wire(),
            "source_key_uid":self.source_key_uid,"source_key_state":key_state,
            "source_association_uid":self.target.association_uid,"source_association_open":self.source_association_open,
            "machine_uid":self.target.machine_uid,"machine_certificate_uid":self.target.machine_certificate_uid,
            "reason":self.reason});
        let details = vec![
            format!("Intent: {}", self.kind.wire()),
            format!(
                "Source key: {} ({})",
                self.source_key_uid.as_deref().unwrap_or("none"),
                key_state.unwrap_or("none")
            ),
            format!("Source interval open: {:?}", self.source_association_open),
            self.reason,
        ];
        Request::post(
            path,
            body,
            Some(Confirmation::RuntimeEnrollment {
                target: self.target,
                transition: true,
                details,
            }),
        )
    }
}

fn step(
    resource: &str,
    value: &str,
    action: &str,
    label: &'static str,
) -> Result<Request, InvalidAction> {
    let value = uid(value)?;
    Request::post(
        format!("/api/{resource}/{value}/{action}"),
        json!({}),
        Some(Confirmation::RuntimeChange {
            label,
            details: vec![value.to_string()],
        }),
    )
}

/// Hash the first PEM certificate's decoded bytes, matching the backend leaf order.
fn submitted_leaf_fingerprint(chain: &str) -> Result<String, InvalidAction> {
    let mut lines = chain.lines();
    if lines.next() != Some("-----BEGIN CERTIFICATE-----") {
        return Err(InvalidAction);
    }
    let mut body = String::new();
    for line in lines {
        if line == "-----END CERTIFICATE-----" {
            let der = STANDARD
                .decode(body.as_bytes())
                .map_err(|_| InvalidAction)?;
            if der.is_empty() {
                return Err(InvalidAction);
            }
            // The backend still owns X.509 parsing, chain and admission validation.
            return Ok(Sha256::digest(der)
                .iter()
                .map(|byte| format!("{byte:02x}"))
                .collect());
        }
        body.push_str(line);
    }
    Err(InvalidAction)
}

fn fingerprint_bytes(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn counter(value: &str) -> Result<u64, InvalidAction> {
    let number = value.parse::<u64>().map_err(|_| InvalidAction)?;
    if number > i64::MAX as u64 || number.to_string() != value {
        return Err(InvalidAction);
    }
    Ok(number)
}

fn page(path: String, before: Option<String>) -> Result<String, InvalidAction> {
    match before {
        None => Ok(path),
        Some(cursor) => Ok(format!("{path}?before={}", uid(&cursor)?)),
    }
}

pub(super) fn uid(value: &str) -> Result<&str, InvalidAction> {
    if uuid(value)?.as_bytes()[14] != b'4'
        || !matches!(value.as_bytes()[19], b'8' | b'9' | b'a' | b'b')
    {
        return Err(InvalidAction);
    }
    Ok(value)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn native_confirmation_hashes_the_retained_leaf_der_not_chain_text() {
        fn pem(payload: &[u8], newline: &str) -> String {
            [
                "-----BEGIN CERTIFICATE-----".to_owned(),
                STANDARD.encode(payload),
                "-----END CERTIFICATE-----".to_owned(),
            ]
            .join(newline)
        }
        let machine = uuid::Uuid::new_v4().to_string();
        for (leaf, newline, expected) in [
            (
                b"abc",
                "\n",
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            ),
            (
                b"abc",
                "\r\n",
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            ),
            (
                b"def",
                "\n",
                "cb8379ac2098aa165029e3938a51da0bcecfc008fd6795f401178647f96c5b34",
            ),
        ] {
            let chain = format!("{}{newline}{}", pem(leaf, newline), pem(b"issuer", newline));
            let request = RuntimeAction::RegisterCertificate {
                machine_uid: machine.clone(),
                certificate_chain: chain.clone(),
            }
            .request()
            .unwrap();
            assert_eq!(
                serde_json::from_slice::<serde_json::Value>(&request.body.unwrap()).unwrap(),
                json!({"certificate_chain": chain})
            );
            assert!(matches!(
                request.confirmation,
                Some(Confirmation::RuntimeChange { details, .. })
                    if details == [format!("Machine UUID: {machine}"),
                                   format!("Submitted leaf SHA-256: {expected}")]
            ));
        }
    }

    #[test]
    fn capability_publication_binds_exact_document_and_preserves_large_base_ordinal() {
        let agent = uuid::Uuid::new_v4().to_string();
        let before = uuid::Uuid::new_v4().to_string();
        let command: RuntimeAction = serde_json::from_value(json!({
            "action":"publish_manifest", "subject":"agent", "subject_uid":agent,
            "expected_revision_uid":before, "expected_high_water":"9007199254740993",
            "document":{"version":1,"claims":[]},
        }))
        .unwrap();
        let req = command.request().unwrap();
        assert_eq!(req.path, format!("/api/agents/{agent}/capability-manifest"));
        let encoded: serde_json::Value = serde_json::from_slice(&req.body.unwrap()).unwrap();
        assert_eq!(
            encoded["expected_high_water"].as_u64(),
            Some(9007199254740993)
        );
        let known = "b9f83700c2b9b83fbe7a48601abcfc11010e944904425c5c1789c3ea45be3c38";
        assert_eq!(encoded["document_digest"], known);
        assert!(
            matches!(req.confirmation,Some(Confirmation::Pass4Change{details,receipt:"manifest",..})
            if details.iter().any(|line| line.contains(known)))
        );
    }

    #[test]
    fn presence_and_history_are_read_only_and_cursors_cannot_inject_queries() {
        let id = uuid::Uuid::new_v4().to_string();
        let req = RuntimeAction::Presence {
            runtime_uid: id.clone(),
        }
        .request()
        .unwrap();
        assert_eq!(req.method, reqwest::Method::GET);
        assert!(req.body.is_none() && req.confirmation.is_none());
        assert_eq!(req.path, format!("/api/runtimes/{id}/presence"));
        let request = RuntimeAction::Verifications {
            revision_uid: id.clone(),
            before: Some(id.clone()),
        }
        .request()
        .unwrap();
        assert_eq!(
            request.path,
            format!("/api/capability-manifest-revisions/{id}/verifications?before={id}")
        );
        assert!(RuntimeAction::Observations {
            runtime_uid: id,
            before: Some("x&test=1".into())
        }
        .request()
        .is_err());
    }

    #[test]
    fn only_exact_runtime_paths_and_typed_approval_intents_are_accepted() {
        let id = uuid::Uuid::new_v4().to_string();
        let request = RuntimeAction::ApproveReplacement { uid: id.clone() }
            .request()
            .unwrap();
        assert_eq!(
            request.path,
            format!("/api/runtime-authentication-operations/{id}/authorize-replacement")
        );
        assert!(
            matches!(request.confirmation,Some(Confirmation::RuntimeReplacement {uid}) if uid==id)
        );
        assert!(serde_json::from_value::<RuntimeAction>(json!({
            "action":"approve_replacement","uid":id,"proposal":{"counter":1},
        }))
        .is_err());
        assert!(RuntimeAction::Certificate {
            uid: "abc/?".into()
        }
        .request()
        .is_err());
    }
}
