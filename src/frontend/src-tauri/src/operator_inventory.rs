//! Capture public Runtime authority evidence without modifying Caddy or provisioning keys.

use super::operator_client::Scope;
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{collections::BTreeSet, fs, io::Read, os::windows::fs::MetadataExt, path::Path};
use uuid::Uuid;

const MAX_BYTES: usize = 4 * 1024 * 1024;
const MAX_ENTRIES: usize = 16_384;
const MAX_PEM: u64 = 32_768;
const REPARSE_POINT: u32 = 0x400;

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Entry {
    kind: String,
    uid: Uuid,
    state: String,
    fingerprint: Option<String>,
    epoch: Option<u64>,
    runtime_uid: Option<Uuid>,
    machine_uid: Option<Uuid>,
    leaf_key_fingerprint: Option<String>,
    issuer_serial_digest: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct ParticipationCapture {
    runtime_uid: Uuid,
    mode: String,
    version: u64,
    operation_uid: Option<Uuid>,
    changed_at: Option<String>,
    recovery_uid: Option<Uuid>,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct ManifestCapture {
    uid: Uuid,
    agent_uid: Uuid,
    runtime_uid: Option<Uuid>,
    revision_uid: Uuid,
    revision_digest: String,
    high_water: u64,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct VerificationCapture {
    uid: Uuid,
    revision_uid: Uuid,
    criterion_digest: String,
    scope_digest: String,
    result_digest: String,
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Pass4Capture {
    modes: Vec<ParticipationCapture>,
    manifest_heads: Vec<ManifestCapture>,
    verification_heads: Vec<VerificationCapture>,
}

impl Pass4Capture {
    fn size(&self) -> usize {
        self.modes.len() + self.manifest_heads.len() + self.verification_heads.len()
    }

    fn valid(&self, entries: &[Entry]) -> bool {
        let runtimes: BTreeSet<_> = entries
            .iter()
            .filter(|row| row.kind == "runtime")
            .map(|row| row.uid)
            .collect();
        let captured: BTreeSet<_> = self.modes.iter().map(|row| row.runtime_uid).collect();
        captured == runtimes
            && captured.len() == self.modes.len()
            && self.modes.iter().all(|row| {
                row.version <= i64::MAX as u64
                    && match row.version {
                        0 => {
                            row.mode == "normal"
                                && row.operation_uid.is_none()
                                && row.changed_at.is_none()
                                && row.recovery_uid.is_none()
                        }
                        _ => {
                            matches!(row.mode.as_str(), "normal" | "draining")
                                && (row.operation_uid.is_some_and(|uid| !uid.is_nil())
                                    ^ row.recovery_uid.is_some_and(|uid| !uid.is_nil()))
                                && row.changed_at.as_deref().is_some_and(|v| {
                                    time::OffsetDateTime::parse(
                                        v,
                                        &time::format_description::well_known::Rfc3339,
                                    )
                                    .is_ok()
                                })
                        }
                    }
            })
            && self.manifest_heads.iter().all(|row| {
                !row.uid.is_nil()
                    && !row.revision_uid.is_nil()
                    && !row.agent_uid.is_nil()
                    && row.runtime_uid.is_none_or(|uid| !uid.is_nil())
                    && row.high_water > 0
                    && row.high_water <= i64::MAX as u64
                    && valid_digest(&row.revision_digest)
            })
            && self
                .manifest_heads
                .iter()
                .map(|row| row.uid)
                .collect::<BTreeSet<_>>()
                .len()
                == self.manifest_heads.len()
            && self
                .manifest_heads
                .iter()
                .map(|row| row.revision_uid)
                .collect::<BTreeSet<_>>()
                .len()
                == self.manifest_heads.len()
            && self
                .manifest_heads
                .iter()
                .map(|row| (row.agent_uid, row.runtime_uid))
                .collect::<BTreeSet<_>>()
                .len()
                == self.manifest_heads.len()
            && self.verification_heads.iter().all(|row| {
                !row.uid.is_nil()
                    && !row.revision_uid.is_nil()
                    && valid_digest(&row.criterion_digest)
                    && valid_digest(&row.scope_digest)
                    && valid_digest(&row.result_digest)
            })
            && self
                .verification_heads
                .iter()
                .map(|row| row.uid)
                .collect::<BTreeSet<_>>()
                .len()
                == self.verification_heads.len()
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct TrustInventory {
    version: u32,
    installation_uid: Uuid,
    owner_uid: Uuid,
    source_system_identifier: u64,
    source_database_oid: u32,
    source_epoch: u64,
    operation_uid: Uuid,
    restore_intent_uid: Option<Uuid>,
    recovery_operation_uid: Option<Uuid>,
    captured_at: String,
    entries: Vec<Entry>,
    allowlist: Vec<String>,
    pass4: Pass4Capture,
}

impl TrustInventory {
    pub fn decode(bytes: &[u8]) -> Result<Self, ()> {
        if bytes.is_empty() || bytes.len() > MAX_BYTES {
            return Err(());
        }
        let value: Self = serde_json::from_slice(bytes).map_err(|_| ())?;
        if value.version != 2
            || value.installation_uid.is_nil()
            || value.owner_uid.is_nil()
            || value.operation_uid.is_nil()
            || value.source_system_identifier == 0
            || value.source_database_oid == 0
            || value.source_epoch == 0
            || value.entries.len() + value.allowlist.len() + value.pass4.size() > MAX_ENTRIES
            || !value.pass4.valid(&value.entries)
            || value.allowlist.iter().any(|fp| !valid_digest(fp))
            || value.allowlist.iter().collect::<BTreeSet<_>>().len() != value.allowlist.len()
            || value.entries.iter().any(|row| {
                row.uid.is_nil()
                    || row.fingerprint.as_ref().is_some_and(|fp| !valid_digest(fp))
                    || row
                        .leaf_key_fingerprint
                        .as_ref()
                        .is_some_and(|fp| !valid_digest(fp))
                    || row
                        .issuer_serial_digest
                        .as_ref()
                        .is_some_and(|fp| !valid_digest(fp))
                    || row
                        .epoch
                        .is_some_and(|epoch| epoch == 0 || epoch > value.source_epoch)
            })
            || value
                .entries
                .iter()
                .map(|row| (&row.kind, row.uid))
                .collect::<BTreeSet<_>>()
                .len()
                != value.entries.len()
        {
            return Err(());
        }
        Ok(value)
    }

    pub fn encode(&self) -> Result<Vec<u8>, ()> {
        let raw = serde_json::to_vec(self).map_err(|_| ())?;
        Self::decode(&raw)?;
        Ok(raw)
    }

    pub fn is_for_epoch(&self, installation: Uuid, owner: Uuid, epoch: u64) -> bool {
        self.installation_uid == installation
            && self.owner_uid == owner
            && self.source_epoch == epoch
    }

    pub fn stale_for(&self, scope: &Scope) -> bool {
        self.installation_uid == scope.installation_uid
            && self.owner_uid == scope.owner_uid
            && self.source_epoch < scope.prior_epoch
            && self.restore_intent_uid == Some(self.operation_uid)
            && self.recovery_operation_uid.is_none()
    }

    pub fn latched_capture(
        &self,
        installation: Uuid,
        owner: Uuid,
        epoch: u64,
        system: u64,
        oid: u32,
        restore_uid: Option<Uuid>,
    ) -> bool {
        restore_uid == Some(self.operation_uid)
            && self.is_for_epoch(installation, owner, epoch)
            && self.restore_intent_uid == Some(self.operation_uid)
            && self.recovery_operation_uid.is_none()
            && self.source_system_identifier == system
            && self.source_database_oid == oid
    }

    pub fn restore_capture_matches(&self, scope: &Scope, exact_source: bool) -> bool {
        self.is_for_epoch(scope.installation_uid, scope.owner_uid, scope.prior_epoch)
            && self.restore_intent_uid == Some(self.operation_uid)
            && self.recovery_operation_uid.is_none()
            && (!exact_source
                || (self.operation_uid == scope.operation_uid && self.same_database(scope)))
    }

    fn same_database(&self, scope: &Scope) -> bool {
        self.source_system_identifier.to_string() == scope.database.system_identifier
            && self.source_database_oid == scope.database.database_oid
    }

    pub fn exported_for(&self, scope: &Scope, restore: bool) -> bool {
        self.allowlist.is_empty()
            && if restore {
                self.restore_capture_matches(scope, true)
            } else {
                self.is_for_epoch(scope.installation_uid, scope.owner_uid, scope.prior_epoch)
                    && self.same_database(scope)
                    && self.operation_uid == scope.operation_uid
                    && self.restore_intent_uid.is_none()
                    && self.recovery_operation_uid == Some(scope.operation_uid)
            }
    }

    pub fn observe_allowlist(&mut self) -> Result<(), ()> {
        // The same explicit Windows directory supplies the read-only leaf mount in Compose.
        // No alternate discovery, no Caddy admin requests, and no access to signing material.
        let path = std::env::var_os("LIGHTHOUSE_ALLOWED_CLIENTS_DIRECTORY").ok_or(())?;
        let path = Path::new(&path);
        if !path.is_absolute()
            || path.ancestors().any(|ancestor| {
                fs::symlink_metadata(ancestor)
                    .map_or(true, |m| m.file_attributes() & REPARSE_POINT != 0)
            })
        {
            return Err(());
        }
        let available = MAX_ENTRIES - self.entries.len() - self.pass4.size();
        let first = public_leaves(path, available)?;
        if first != public_leaves(path, available)? {
            return Err(());
        }
        self.allowlist = first;
        Ok(())
    }

    pub fn bind_restore(mut self, scope: &Scope, expected: Uuid) -> Result<Self, ()> {
        if expected != self.operation_uid || !self.restore_capture_matches(scope, false) {
            return Err(());
        }
        self.recovery_operation_uid = Some(scope.operation_uid);
        Ok(self)
    }

    pub fn is_final_for(&self, scope: &Scope, restore_uid: Option<Uuid>) -> bool {
        self.is_for_epoch(scope.installation_uid, scope.owner_uid, scope.prior_epoch)
            && self.recovery_operation_uid == Some(scope.operation_uid)
            && self.restore_intent_uid == restore_uid
            && match self.restore_intent_uid {
                Some(uid) => uid == self.operation_uid,
                None => self.operation_uid == scope.operation_uid && self.same_database(scope),
            }
    }
}

pub(super) fn valid_digest(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn public_leaves(root: &Path, available: usize) -> Result<Vec<String>, ()> {
    let mut fingerprints = BTreeSet::new();
    let mut count = 0;
    visit(root, 0, available, &mut count, &mut fingerprints)?;
    Ok(fingerprints.into_iter().collect())
}

fn visit(
    path: &Path,
    depth: usize,
    available: usize,
    count: &mut usize,
    fingerprints: &mut BTreeSet<String>,
) -> Result<(), ()> {
    if depth > 16 {
        return Err(());
    }
    for entry in fs::read_dir(path).map_err(|_| ())? {
        let path = entry.map_err(|_| ())?.path();
        let meta = fs::symlink_metadata(&path).map_err(|_| ())?;
        *count += 1;
        if *count > MAX_ENTRIES || meta.file_attributes() & REPARSE_POINT != 0 {
            return Err(());
        }
        if meta.is_dir() {
            visit(&path, depth + 1, available, count, fingerprints)?;
        } else if meta.is_file() && meta.len() <= MAX_PEM {
            let mut pem = String::new();
            fs::File::open(path)
                .map_err(|_| ())?
                .take(MAX_PEM + 1)
                .read_to_string(&mut pem)
                .map_err(|_| ())?;
            if pem.len() as u64 != meta.len() {
                return Err(());
            }
            fingerprints.insert(public_leaf_fingerprint(&pem)?);
            if fingerprints.len() > available {
                return Err(());
            }
        } else {
            return Err(());
        }
    }
    Ok(())
}

fn public_leaf_fingerprint(pem: &str) -> Result<String, ()> {
    let mut lines = pem.trim().lines();
    if lines.next() != Some("-----BEGIN CERTIFICATE-----")
        || lines.next_back() != Some("-----END CERTIFICATE-----")
    {
        return Err(());
    }
    let body: String = lines.collect();
    let der = STANDARD.decode(body.as_bytes()).map_err(|_| ())?;
    if der.len() < 64 || der.first() != Some(&0x30) || STANDARD.encode(&der) != body {
        return Err(());
    }
    // The Caddy deployment validator checks X.509/CA/EKU; evidence hashes the same DER bytes.
    Ok(Sha256::digest(&der)
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn public_leaf_hash_rejects_extra_pem_blocks_and_private_material() {
        let mut der = vec![0; 64];
        der[0] = 0x30;
        let leaf = format!(
            "-----BEGIN CERTIFICATE-----\n{}\n-----END CERTIFICATE-----",
            STANDARD.encode(&der)
        );
        assert!(valid_digest(&public_leaf_fingerprint(&leaf).unwrap()));
        assert!(public_leaf_fingerprint(&format!("{leaf}\n{leaf}")).is_err());
        assert!(public_leaf_fingerprint(&leaf.replace("CERTIFICATE", "PRIVATE KEY")).is_err());
    }

    #[test]
    fn transport_rejects_oversized_capture_and_mismatched_latch() {
        let scope = Scope {
            operation_uid: Uuid::new_v4(),
            installation_uid: Uuid::new_v4(),
            owner_uid: Uuid::new_v4(),
            mode: super::super::operator_client::Mode::RecoveryPending,
            prior_epoch: 3,
            next_epoch: 4,
            database: super::super::operator_client::DatabaseStamp {
                system_identifier: "99".to_string(),
                database_oid: 17,
            },
        };
        let original = Uuid::new_v4();
        let value = TrustInventory {
            version: 2,
            installation_uid: scope.installation_uid,
            owner_uid: scope.owner_uid,
            source_system_identifier: 70,
            source_database_oid: 11,
            source_epoch: 3,
            operation_uid: original,
            restore_intent_uid: Some(original),
            recovery_operation_uid: None,
            captured_at: "2026-12-02T00:00:00Z".to_string(),
            entries: vec![],
            pass4: Pass4Capture::default(),
            allowlist: vec![],
        };
        assert!(TrustInventory::decode(&vec![b' '; MAX_BYTES + 1]).is_err());
        assert!(value.clone().bind_restore(&scope, Uuid::new_v4()).is_err());
        let bound = value.bind_restore(&scope, original).unwrap();
        assert!(bound.is_final_for(&scope, Some(original)));
        assert!(!bound.is_final_for(&scope, None));
        assert_eq!(
            TrustInventory::decode(&bound.encode().unwrap()).unwrap(),
            bound
        );
    }
}
