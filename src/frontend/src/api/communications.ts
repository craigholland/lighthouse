/** Typed native IPC boundary; Rust -> Backend -> Node owns authority and history. */
import { Channel, invoke } from "@tauri-apps/api/core";

export type Participant =
  | { kind: "OWNER" }
  | { kind: "PROJECT_ROLE"; project_role_uid: string };

export interface MessageDraft {
  project_uid: string;
  recipient: Participant;
  content: string;
  reply_to_uid: string | null;
}

export interface Message extends MessageDraft {
  uid: string;
  sender: Participant;
  created_datetime: string;
}

export interface Envelope {
  message: Message;
  status: "PENDING" | "DELIVERED" | "READ";
  accepted_datetime: string;
  delivered_datetime: string | null;
  read_datetime: string | null;
}

export interface ProjectRole {
  uid: string;
  project_uid: string;
  name: string;
  description: string;
  responsibilities: string[];
  permissions: string[];
}

export interface RoleAssignment {
  uid: string;
  project_role_uid: string;
  runtime_uid: string;
  assigned_datetime: string;
  released_datetime: string | null;
}

export interface ParticipationView {
  project_uid: string;
  roles: ProjectRole[];
  assignments: RoleAssignment[];
}

export interface ProjectLifecycle {
  project_uid: string;
  state: "ACTIVE" | "INACTIVE";
}

/** Explicit Owner lifecycle; full existing workspace migration remains MVP-11. */
export const getProjectLifecycle = (projectUid: string): Promise<ProjectLifecycle> =>
  invoke("get_project_lifecycle", { projectUid });

export const deactivateProject = (projectUid: string): Promise<ProjectLifecycle> =>
  invoke("deactivate_project", { projectUid });

export const reactivateProject = (projectUid: string): Promise<ProjectLifecycle> =>
  invoke("reactivate_project", { projectUid });

export const releaseProjectRole = (assignmentUid: string): Promise<RoleAssignment> =>
  invoke("release_project_role", { assignmentUid });

export const replaceProjectRole = (roleUid: string, runtimeUid: string, expectedAssignmentUid: string): Promise<RoleAssignment> =>
  invoke("replace_project_role", { roleUid, runtimeUid, expectedAssignmentUid });

export interface OwnerJournalEntry {
  envelope: Envelope;
  submission: { runtime_uid: string; role_assignment_uid: string } | null;
  attempts: {
    message_uid: string;
    runtime_uid: string;
    role_assignment_uid: string;
    correlation_uid: string;
    started_datetime: string;
    acknowledgement_allowed: boolean;
    offer_count: number;
    outcome: 'UNCERTAIN' | 'NOT_ACCEPTED' | 'PERMANENT_FAILURE' | null;
    retry_after_datetime: string | null;
    retry_requested: boolean;
  }[];
  diagnostic: string;
}

/** Rejected native mutation outcome; uncertainty must not trigger a new preparation. */
export interface CommunicationFailure {
  detail: string;
  outcome_unknown: boolean;
}

/** Latest-record upserts; merge by Message UID before retaining next_cursor. */
export interface ConversationChanges {
  project_uid: string;
  entries: OwnerJournalEntry[];
  next_cursor: string;
  has_more: boolean;
}

export const getProjectChanges = (projectUid: string, cursor = "", limit = 50): Promise<ConversationChanges> =>
  invoke("get_project_changes", { projectUid, cursor, limit });

/** One page per watch; apply it before rearming. Cancel on Project navigation. */
export const watchProjectConversation = (projectUid: string, cursor: string, onChanges: Channel<ConversationChanges>): Promise<void> =>
  invoke("watch_project_conversation", { projectUid, cursor, onChanges });

export const stopProjectConversationWatch = (): Promise<void> =>
  invoke("stop_project_conversation_watch");

export const createProjectRole = (role: Omit<ProjectRole, "uid">): Promise<ProjectRole> =>
  invoke("create_project_role", { role });

export const assignProjectRole = (roleUid: string, runtimeUid: string): Promise<RoleAssignment> =>
  invoke("assign_project_role", { roleUid, runtimeUid });

export const getProjectParticipation = (projectUid: string): Promise<ParticipationView> =>
  invoke("get_project_participation", { projectUid });

/** Retain the full prepared value through submit/retry; never prepare again on uncertainty. */
export const prepareProjectMessage = (draft: MessageDraft): Promise<Message> =>
  invoke("prepare_project_message", { draft });

export const submitProjectMessage = (message: Message): Promise<Envelope> =>
  invoke("submit_project_message", { message });

export const getProjectConversation = (projectUid: string, limit = 50): Promise<OwnerJournalEntry[]> =>
  invoke("get_project_conversation", { projectUid, limit });

export const markProjectMessageRead = (messageUid: string): Promise<Envelope> =>
  invoke("mark_project_message_read", { messageUid });

/** Request one safe delivery offer without changing the Message or its UID. */
export const requestProjectMessageRetry = (messageUid: string): Promise<Envelope> =>
  invoke("request_project_message_retry", { messageUid });
