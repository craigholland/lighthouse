//! Proxy Owner mode and observation commands through the verified native Backend.

use tonic::{transport::Channel, Status};
use uuid::Uuid;

use crate::native_enrollment::{lighthouse, NativeClient};
use crate::node_contracts as view;
use lighthouse::backend::node_administration::v1 as backend;
use lighthouse::common::v1 as common;
use lighthouse::node::{administration::v1 as node, runtime::v1 as runtime};

type Client = backend::node_administration_service_client::NodeAdministrationServiceClient<Channel>;

fn client(conn: &NativeClient) -> Client {
    Client::new(conn.channel.clone())
}

fn uid(value: String) -> Result<String, String> {
    if Uuid::parse_str(&value).is_ok_and(|id| id.to_string() == value) {
        Ok(value)
    } else {
        Err("Invalid native Node identity.".into())
    }
}

fn invalid() -> String {
    "Node returned incomplete administration data.".into()
}

fn failure(status: Status, mutation: bool) -> String {
    use tonic::Code;
    if mutation && (status.metadata().get("lighthouse-outcome-unknown").is_some_and(|v| v == "true")
        || matches!(status.code(), Code::Unavailable | Code::DeadlineExceeded | Code::Cancelled | Code::Unknown))
    {
        return "Mode change unconfirmed. Refresh Node status before retrying.".into();
    }
    match status.code() {
        Code::Unauthenticated | Code::PermissionDenied => "Node administration is not authorized.",
        Code::InvalidArgument | Code::NotFound => "Node administration input or identity is not available.",
        _ => "Node administration is unavailable; its process state is not known.",
    }.into()
}

fn mode(value: i32) -> Result<String, String> {
    let value = node::NodeAvailability::try_from(value).map_err(|_| invalid())?;
    Ok(value.as_str_name().trim_start_matches("NODE_AVAILABILITY_").into())
}

fn operational(value: Option<i32>) -> Result<String, String> {
    let value = value.and_then(|v| common::OperationalState::try_from(v).ok()).ok_or_else(invalid)?;
    Ok(value.as_str_name().trim_start_matches("OPERATIONAL_STATE_").into())
}

fn status(value: Option<node::GetStatusResponse>) -> Result<view::NodeStatus, String> {
    let value = value.ok_or_else(invalid)?;
    let identity = value.node.map(|node| Ok::<_, String>(view::NodeIdentity {
        uid: uid(node.uid)?, machine_uid: uid(node.machine_uid)?,
    })).transpose()?;
    Ok(view::NodeStatus { node: identity, desired_mode: value.desired_mode.map(mode).transpose()?,
        ready: value.ready, postgres_ready: value.postgres_ready, redis_ready: value.redis_ready,
        interfaces_ready: value.interfaces_ready, detail: value.detail })
}

fn observation(row: node::RuntimeOperationalView, expected: &str) -> Result<view::RuntimeOperationalView, String> {
    if row.runtime_uid != expected {
        return Err(invalid());
    }
    let evidence = row.observation.map(|value| {
        if value.runtime_uid != expected {
            return Err(invalid());
        }
        let source = value.source.and_then(|v| common::ObservationSource::try_from(v).ok()).ok_or_else(invalid)?;
        Ok(view::RuntimeObservation { runtime_uid: value.runtime_uid, state: operational(value.state)?,
            source: source.as_str_name().trim_start_matches("OBSERVATION_SOURCE_").into(),
            observed_datetime: value.observed_datetime.ok_or_else(invalid)?.to_string() })
    }).transpose()?;
    let connection = row.connection_state.map(|v| {
        let state = runtime::ConnectionState::try_from(v).map_err(|_| invalid())?;
        Ok::<_, String>(state.as_str_name().trim_start_matches("CONNECTION_STATE_").into())
    }).transpose()?;
    Ok(view::RuntimeOperationalView { runtime_uid: row.runtime_uid, connection_state: connection,
        operational_state: operational(row.operational_state)?, observation: evidence, stale: row.stale })
}

#[tauri::command]
pub async fn get_node_status() -> Result<view::NodeStatus, String> {
    let conn = NativeClient::connect().await?;
    let response = client(&conn).get_status(conn.request(backend::GetStatusRequest {}))
        .await.map_err(|e| failure(e, false))?.into_inner();
    status(response.status)
}

#[tauri::command]
pub async fn set_node_mode(mode: String) -> Result<view::NodeStatus, String> {
    let mode = match mode.as_str() {
        "ENABLED" => node::NodeAvailability::Enabled,
        "SUSPENDED" => node::NodeAvailability::Suspended,
        _ => return Err("Invalid desired Node mode.".into()),
    };
    let conn = NativeClient::connect().await?;
    let response = client(&conn).set_mode(conn.request(backend::SetModeRequest { desired_mode: Some(mode.into()) }))
        .await.map_err(|e| failure(e, true))?.into_inner();
    status(response.status)
}

#[tauri::command]
pub async fn get_runtime_observations(runtime_uids: Vec<String>) -> Result<Vec<view::RuntimeOperationalView>, String> {
    if runtime_uids.len() > 100 {
        return Err("Too many Runtime identities.".into());
    }
    let runtime_uids = runtime_uids.into_iter().map(uid).collect::<Result<Vec<_>, _>>()?;
    let conn = NativeClient::connect().await?;
    let response = client(&conn).get_observations(conn.request(backend::GetObservationsRequest {
        runtime_uids: runtime_uids.clone(),
    })).await.map_err(|e| failure(e, false))?.into_inner();
    if runtime_uids.len() != response.runtimes.len() {
        return Err(invalid());
    }
    response.runtimes.into_iter().zip(runtime_uids.iter()).map(|(row, expected)| observation(row, expected)).collect()
}

#[cfg(all(test, windows))]
mod tests {
    /// Read, enable and inspect through the disposable native TLS Owner endpoint.
    #[test]
    #[ignore = "requires disposable Node mode/observation TLS fixture"]
    fn native_operation() {
        let runtime = std::env::var("LIGHTHOUSE_TEST_NATIVE_RUNTIME_UID").unwrap();
        tauri::async_runtime::block_on(async {
            let before = super::get_node_status().await.unwrap();
            assert!(before.ready);
            assert_eq!(before.desired_mode.as_deref(), Some("SUSPENDED"));
            let view = super::get_runtime_observations(vec![runtime.clone()]).await.unwrap();
            assert_eq!(view[0].runtime_uid, runtime);
            assert_eq!(view[0].operational_state, "UNKNOWN");
            let enabled = super::set_node_mode("ENABLED".into()).await.unwrap();
            assert!(enabled.ready);
            assert_eq!(enabled.desired_mode.as_deref(), Some("ENABLED"));
        });
    }
}
