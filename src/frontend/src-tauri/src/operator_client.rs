/*! Exact non-WebView transport for the separate elevated operator. */

use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::Path;
use uuid::Uuid;
use zeroize::Zeroizing;

use super::operator_inventory::{valid_digest, TrustInventory};
use super::owner_transport::{OperatorStage, OwnerTransport};

#[derive(Debug, PartialEq, Eq)]
pub(super) enum OperatorError {
    Invalid,
    Unavailable,
    Held,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum Mode {
    BootstrapPending,
    RecoveryPending,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct DatabaseStamp {
    pub system_identifier: String,
    pub database_oid: u32,
}

#[derive(Clone, Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Scope {
    pub operation_uid: Uuid,
    pub installation_uid: Uuid,
    pub owner_uid: Uuid,
    pub mode: Mode,
    pub prior_epoch: u64,
    pub next_epoch: u64,
    pub database: DatabaseStamp,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Receipt {
    status: String,
    operation_uid: Uuid,
    installation_uid: Uuid,
    owner_uid: Uuid,
    mode: Mode,
    prior_epoch: u64,
    next_epoch: u64,
    database: DatabaseStamp,
    recovery_code_uid: Uuid,
    committed_at: String,
    runtime_inventory_digest: Option<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RestoreReceipt {
    status: String,
    operation_uid: Uuid,
    installation_uid: Uuid,
    owner_uid: Uuid,
    authority_epoch: u64,
    database: DatabaseStamp,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Options {
    options: Value,
}

pub(super) struct OperatorClient {
    transport: OwnerTransport,
    scope: Scope,
    proof: Zeroizing<String>,
}

impl OperatorClient {
    pub fn new(ca: &Path, scope: Scope, proof: Zeroizing<[u8; 32]>) -> Result<Self, OperatorError> {
        let transport = OwnerTransport::from_ca(ca).map_err(|_| OperatorError::Unavailable)?;
        let proof = Zeroizing::new(URL_SAFE_NO_PAD.encode(&*proof));
        Ok(Self {
            transport,
            scope,
            proof,
        })
    }

    pub fn begin(&self) -> Result<Value, OperatorError> {
        self.call::<Options>(
            OperatorStage::Begin,
            json!({
                "operation_uid": self.scope.operation_uid, "mode": self.scope.mode,
            }),
        )
        .map(|value| value.options)
    }

    pub fn register(&self, credential: Value) -> Result<Value, OperatorError> {
        self.call::<Options>(
            OperatorStage::Register,
            json!({
                "operation_uid": self.scope.operation_uid, "credential": credential,
            }),
        )
        .map(|value| value.options)
    }

    pub fn finish(
        &self,
        credential: Value,
        recovery: Uuid,
        digest: Option<&str>,
    ) -> Result<(), OperatorError> {
        let receipt = self.call::<Receipt>(OperatorStage::Finish, json!({
            "operation_uid": self.scope.operation_uid, "credential": credential, "recovery_code_uid": recovery,
        }))?;
        self.scope.verify_receipt(receipt, recovery, digest)
    }

    pub fn receipt(&self, recovery: Uuid, digest: Option<&str>) -> Result<(), OperatorError> {
        let receipt = self.call::<Receipt>(
            OperatorStage::Receipt,
            json!({"operation_uid": self.scope.operation_uid}),
        )?;
        self.scope.verify_receipt(receipt, recovery, digest)
    }

    pub fn trust_inventory(&self, restore: bool) -> Result<TrustInventory, OperatorError> {
        let value: TrustInventory = self.call(
            OperatorStage::TrustInventory,
            json!({"operation_uid":self.scope.operation_uid,"source":if restore {"restore"} else {"recovery"}}),
        )?;
        if self.scope.mode != Mode::RecoveryPending || !value.exported_for(&self.scope, restore) {
            return Err(OperatorError::Held);
        }
        // Enforce the bound a second time on the exact typed representation.
        value.encode().map_err(|_| OperatorError::Held)?;
        Ok(value)
    }

    pub fn restore_fence(&self, prepare: bool) -> Result<(), OperatorError> {
        let stage = if prepare {
            OperatorStage::RestorePrepare
        } else {
            OperatorStage::RestoreStatus
        };
        let result =
            self.call::<RestoreReceipt>(stage, json!({"operation_uid": self.scope.operation_uid}))?;
        if result.status != "recovery_required"
            || result.operation_uid != self.scope.operation_uid
            || result.installation_uid != self.scope.installation_uid
            || result.owner_uid != self.scope.owner_uid
            || result.authority_epoch != self.scope.prior_epoch
            || result.database != self.scope.database
        {
            return Err(OperatorError::Held);
        }
        Ok(())
    }

    pub fn abandon_expired(&self) -> Result<(), OperatorError> {
        let result = self.call::<RestoreReceipt>(
            OperatorStage::Abandon,
            json!({"operation_uid": self.scope.operation_uid}),
        )?;
        if result.status != "abandoned"
            || result.operation_uid != self.scope.operation_uid
            || result.installation_uid != self.scope.installation_uid
            || result.owner_uid != self.scope.owner_uid
            || result.authority_epoch != self.scope.prior_epoch
            || result.database != self.scope.database
        {
            return Err(OperatorError::Held);
        }
        Ok(())
    }

    fn call<T: for<'a> Deserialize<'a>>(
        &self,
        stage: OperatorStage,
        data: Value,
    ) -> Result<T, OperatorError> {
        let body = serde_json::to_vec(&data).map_err(|_| OperatorError::Invalid)?;
        let result = self
            .transport
            .operator(stage, body, &self.proof)
            .map_err(|_| OperatorError::Unavailable)?;
        match result.status.as_u16() {
            200 => serde_json::from_str(&result.body).map_err(|_| OperatorError::Held),
            400 | 401 | 403 => Err(OperatorError::Invalid),
            409 => Err(OperatorError::Held),
            _ => Err(OperatorError::Unavailable),
        }
    }
}

impl Scope {
    fn verify_receipt(
        &self,
        receipt: Receipt,
        recovery: Uuid,
        digest: Option<&str>,
    ) -> Result<(), OperatorError> {
        if receipt.status != "committed"
            || receipt.operation_uid != self.operation_uid
            || receipt.installation_uid != self.installation_uid
            || receipt.owner_uid != self.owner_uid
            || receipt.mode != self.mode
            || receipt.prior_epoch != self.prior_epoch
            || receipt.next_epoch != self.next_epoch
            || receipt.database != self.database
            || recovery.is_nil()
            || receipt.recovery_code_uid != recovery
            || (self.mode == Mode::RecoveryPending) != digest.is_some()
            || digest.is_some_and(|value| !valid_digest(value))
            || receipt.runtime_inventory_digest.as_deref() != digest
            || receipt.committed_at.len() < 20
            || !receipt.committed_at.ends_with("+00:00")
        {
            return Err(OperatorError::Held);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_scope_and_recovery_identifier_required_to_finalize() {
        let scope = Scope {
            operation_uid: Uuid::new_v4(),
            installation_uid: Uuid::new_v4(),
            owner_uid: Uuid::new_v4(),
            mode: Mode::RecoveryPending,
            prior_epoch: 8,
            next_epoch: 9,
            database: DatabaseStamp {
                system_identifier: u64::MAX.to_string(),
                database_oid: 17,
            },
        };
        let selected = Uuid::new_v4();
        let mut reported = serde_json::to_value(&scope).unwrap();
        reported["status"] = json!("committed");
        reported["recovery_code_uid"] = json!(selected);
        reported["committed_at"] = json!("2026-12-02T00:00:00+00:00");
        let digest = "a".repeat(64);
        reported["runtime_inventory_digest"] = json!(digest);
        assert_eq!(
            scope.verify_receipt(
                serde_json::from_value(reported.clone()).unwrap(),
                selected,
                None
            ),
            Err(OperatorError::Held)
        );
        assert_eq!(
            scope.verify_receipt(
                serde_json::from_value(reported.clone()).unwrap(),
                selected,
                Some(&digest)
            ),
            Ok(())
        );
        assert_eq!(
            scope.verify_receipt(
                serde_json::from_value(reported.clone()).unwrap(),
                Uuid::new_v4(),
                Some(&digest)
            ),
            Err(OperatorError::Held)
        );
        reported["database"]["database_oid"] = json!(18);
        assert_eq!(
            scope.verify_receipt(
                serde_json::from_value(reported).unwrap(),
                selected,
                Some(&digest)
            ),
            Err(OperatorError::Held)
        );
    }
}
