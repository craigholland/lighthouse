//! Native Owner snapshots; unverifiable status is not process-stop evidence.

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct NodeIdentity {
    pub uid: String,
    pub machine_uid: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct NodeStatus {
    pub node: Option<NodeIdentity>,
    pub desired_mode: Option<String>,
    pub ready: bool,
    pub postgres_ready: bool,
    pub redis_ready: bool,
    pub interfaces_ready: bool,
    pub detail: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct RuntimeObservation {
    pub runtime_uid: String,
    pub state: String,
    pub observed_datetime: String,
    pub source: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct RuntimeOperationalView {
    pub runtime_uid: String,
    pub connection_state: Option<String>,
    pub operational_state: String,
    pub observation: Option<RuntimeObservation>,
    pub stale: bool,
}
