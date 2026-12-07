/** Native Owner -> Backend -> Node; Compose retains container lifecycle. */
import { invoke } from "@tauri-apps/api/core";

export type NodeMode = "ENABLED" | "SUSPENDED";
export type OperationalState = "IDLE" | "BUSY" | "AWAITING_INPUT" | "UNKNOWN";

export interface NodeStatus {
  node: { uid: string; machine_uid: string } | null;
  desired_mode: NodeMode | null;
  ready: boolean;
  postgres_ready: boolean;
  redis_ready: boolean;
  interfaces_ready: boolean;
  detail: string;
}

export interface RuntimeObservation {
  runtime_uid: string;
  state: OperationalState;
  observed_datetime: string;
  source: "RUNTIME_REPORTED" | "HOST_OBSERVED";
}

export interface RuntimeOperationalView {
  runtime_uid: string;
  connection_state: "CONNECTED" | "DISCONNECTING" | "DISCONNECTED" | null;
  operational_state: OperationalState;
  observation: RuntimeObservation | null;
  stale: boolean;
}

/** Failure/unreadable mode is unavailable, never proof that the container stopped. */
export const getNodeStatus = (): Promise<NodeStatus> => invoke("get_node_status");

/** Idempotent intent only; refresh after an uncertain outcome rather than retrying automatically. */
export const setNodeMode = (mode: NodeMode): Promise<NodeStatus> => invoke("set_node_mode", { mode });

/** Transient source/freshness snapshots, without a durable presence event log. */
export const getRuntimeObservations = (runtimeUids: string[]): Promise<RuntimeOperationalView[]> =>
  invoke("get_runtime_observations", { runtimeUids });
