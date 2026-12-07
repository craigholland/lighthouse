//! Keep communication RPCs on the verified native Backend connection.

use prost_types::Timestamp;
use std::sync::Mutex;
use tauri::{ipc::Channel as IpcChannel, State};
use tonic::{transport::Channel, Code, Status};
use uuid::Uuid;

use crate::conversation_contracts as ipc;
use crate::native_enrollment::{lighthouse, NativeClient};
use lighthouse::backend::{communications::v1 as communication, participation::v1 as roles};
use lighthouse::common::v1 as wire;

const REQUEST_LIMIT: usize = 256 * 1024;
const RESPONSE_LIMIT: usize = 16 * 1024 * 1024;
type Result<T> = std::result::Result<T, ipc::CommunicationFailure>;

fn failure(detail: &str, outcome_unknown: bool) -> ipc::CommunicationFailure {
    ipc::CommunicationFailure { detail: detail.into(), outcome_unknown }
}

fn invalid() -> ipc::CommunicationFailure {
    failure("Invalid or incomplete communication value.", false)
}

fn rpc_failure(status: Status, mutation: bool) -> ipc::CommunicationFailure {
    let uncertain = mutation
        && (status.metadata().get("lighthouse-outcome-unknown").is_some_and(|v| v == "true")
            || matches!(status.code(), Code::Unavailable | Code::DeadlineExceeded | Code::Cancelled | Code::Unknown));
    let detail = match status.code() {
        _ if uncertain => "Outcome unknown. Refresh history or retry the original Message.",
        Code::ResourceExhausted if status.message() == "Concurrent RPC limit exceeded!" => {
            "The native Backend is busy. Try again."
        }
        Code::ResourceExhausted => "The native Backend or Node reached a request limit. Try again.",
        Code::AlreadyExists => "The Message UID already identifies a different Message.",
        Code::InvalidArgument => "Invalid communication request.",
        Code::PermissionDenied | Code::Unauthenticated => "Communication is not authorized.",
        Code::NotFound => "Requested communication was not found.",
        Code::FailedPrecondition => "Refresh role or Runtime state before trying again.",
        _ => "The native Backend or Node could not complete the request.",
    };
    failure(detail, uncertain)
}

fn history_failure(status: Status) -> ipc::CommunicationFailure {
    let oversized = match status.code() {
        Code::ResourceExhausted => status.message() == "Response exceeds the limit; request fewer records",
        Code::OutOfRange => status.message().starts_with("Error, decoded message length too large:"),
        _ => false,
    };
    if oversized {
        return failure("History exceeds the response limit. Request fewer records.", false);
    }
    rpc_failure(status, false)
}

async fn connect() -> Result<NativeClient> {
    NativeClient::connect().await.map_err(|_| failure("Native Backend connection unavailable.", false))
}

fn uid(value: String) -> Result<String> {
    if Uuid::parse_str(&value).is_ok_and(|identity| identity.to_string() == value) {
        Ok(value)
    } else {
        Err(invalid())
    }
}

fn wire_participant(value: ipc::Participant) -> Result<wire::Participant> {
    use wire::participant::Reference;
    Ok(wire::Participant {
        reference: Some(match value {
            ipc::Participant::Owner => Reference::Owner(wire::Owner {}),
            ipc::Participant::ProjectRole { project_role_uid } => Reference::ProjectRoleUid(uid(project_role_uid)?),
        }),
    })
}

fn native_participant(value: Option<wire::Participant>) -> Result<ipc::Participant> {
    use wire::participant::Reference;
    match value.and_then(|participant| participant.reference) {
        Some(Reference::Owner(_)) => Ok(ipc::Participant::Owner),
        Some(Reference::ProjectRoleUid(id)) => Ok(ipc::Participant::ProjectRole { project_role_uid: uid(id)? }),
        None => Err(invalid()),
    }
}

fn native_message(value: wire::Message) -> Result<ipc::Message> {
    Ok(ipc::Message {
        uid: uid(value.uid)?, project_uid: uid(value.project_uid)?, sender: native_participant(value.sender)?,
        recipient: native_participant(value.recipient)?, content: value.content,
        created_datetime: value.created_datetime.ok_or_else(invalid)?.to_string(),
        reply_to_uid: value.reply_to_uid.map(uid).transpose()?,
    })
}

fn wire_message(value: ipc::Message) -> Result<wire::Message> {
    Ok(wire::Message {
        uid: uid(value.uid)?, project_uid: uid(value.project_uid)?, sender: Some(wire_participant(value.sender)?),
        recipient: Some(wire_participant(value.recipient)?), content: value.content,
        created_datetime: Some(value.created_datetime.parse::<Timestamp>().map_err(|_| invalid())?),
        reply_to_uid: value.reply_to_uid.map(uid).transpose()?,
    })
}

fn envelope(value: Option<wire::Envelope>) -> Result<ipc::Envelope> {
    let value = value.ok_or_else(invalid)?;
    let status = match value.status.and_then(|status| wire::MessageStatus::try_from(status).ok()) {
        Some(wire::MessageStatus::Pending) => ipc::MessageStatus::Pending,
        Some(wire::MessageStatus::Delivered) => ipc::MessageStatus::Delivered,
        Some(wire::MessageStatus::Read) => ipc::MessageStatus::Read,
        None => return Err(invalid()),
    };
    Ok(ipc::Envelope {
        message: native_message(value.message.ok_or_else(invalid)?)?, status,
        accepted_datetime: value.accepted_datetime.ok_or_else(invalid)?.to_string(),
        delivered_datetime: value.delivered_datetime.map(|value| value.to_string()),
        read_datetime: value.read_datetime.map(|value| value.to_string()),
    })
}

fn role(value: wire::ProjectRole) -> Result<ipc::ProjectRole> {
    Ok(ipc::ProjectRole {
        uid: uid(value.uid)?, project_uid: uid(value.project_uid)?, name: value.name,
        description: value.description, responsibilities: value.responsibilities, permissions: value.permissions,
    })
}

fn assignment(value: wire::RoleAssignment) -> Result<ipc::RoleAssignment> {
    Ok(ipc::RoleAssignment {
        uid: uid(value.uid)?, project_role_uid: uid(value.project_role_uid)?, runtime_uid: uid(value.runtime_uid)?,
        assigned_datetime: value.assigned_datetime.ok_or_else(invalid)?.to_string(),
        released_datetime: value.released_datetime.map(|value| value.to_string()),
    })
}

fn submission(value: wire::SubmissionAttribution) -> Result<ipc::SubmissionAttribution> {
    Ok(ipc::SubmissionAttribution {
        runtime_uid: uid(value.runtime_uid)?, role_assignment_uid: uid(value.role_assignment_uid)?,
    })
}

fn attempt(value: wire::DeliveryAttribution) -> Result<ipc::DeliveryAttribution> {
    Ok(ipc::DeliveryAttribution {
        message_uid: uid(value.message_uid)?, runtime_uid: uid(value.runtime_uid)?,
        role_assignment_uid: uid(value.role_assignment_uid)?, correlation_uid: uid(value.correlation_uid)?,
        started_datetime: value.started_datetime.ok_or_else(invalid)?.to_string(),
        acknowledgement_allowed: value.acknowledgement_allowed,
        offer_count: value.offer_count.max(1),
        outcome: value.outcome.and_then(|v| wire::HandoffOutcome::try_from(v).ok()).map(|v| {
            match v {
                wire::HandoffOutcome::Uncertain => "UNCERTAIN",
                wire::HandoffOutcome::NotAccepted => "NOT_ACCEPTED",
                wire::HandoffOutcome::PermanentFailure => "PERMANENT_FAILURE",
            }.to_owned()
        }),
        retry_after_datetime: value.retry_after_datetime.map(|value| value.to_string()),
        retry_requested: value.retry_requested,
    })
}

fn entry(value: wire::OwnerJournalEntry) -> Result<ipc::OwnerJournalEntry> {
    Ok(ipc::OwnerJournalEntry {
        envelope: envelope(value.envelope)?,
        submission: value.submission.map(submission).transpose()?,
        attempts: value.attempts.into_iter().map(attempt).collect::<Result<_>>()?,
        diagnostic: value.diagnostic,
    })
}

fn role_client(conn: &NativeClient) -> roles::project_participation_service_client::ProjectParticipationServiceClient<Channel> {
    roles::project_participation_service_client::ProjectParticipationServiceClient::new(conn.channel.clone())
        .max_encoding_message_size(REQUEST_LIMIT).max_decoding_message_size(RESPONSE_LIMIT)
}

fn communication_client(conn: &NativeClient) -> communication::communications_service_client::CommunicationsServiceClient<Channel> {
    communication::communications_service_client::CommunicationsServiceClient::new(conn.channel.clone())
        .max_encoding_message_size(REQUEST_LIMIT).max_decoding_message_size(RESPONSE_LIMIT)
}

#[tauri::command]
pub async fn create_project_role(role: ipc::ProjectRoleCreate) -> Result<ipc::ProjectRole> {
    let conn = connect().await?;
    let response = role_client(&conn).create_role(conn.request(roles::CreateRoleRequest {
        project_uid: uid(role.project_uid)?, name: role.name, description: role.description,
        responsibilities: role.responsibilities, permissions: role.permissions,
    })).await.map_err(|error| rpc_failure(error, true))?.into_inner();
    self::role(response.role.ok_or_else(invalid)?)
}

#[tauri::command]
pub async fn assign_project_role(role_uid: String, runtime_uid: String) -> Result<ipc::RoleAssignment> {
    let conn = connect().await?;
    let response = role_client(&conn).assign_role(conn.request(roles::AssignRoleRequest {
        project_role_uid: uid(role_uid)?, runtime_uid: uid(runtime_uid)?,
    })).await.map_err(|error| rpc_failure(error, true))?.into_inner();
    assignment(response.assignment.ok_or_else(invalid)?)
}

fn lifecycle_failure(status: Status, mutation: bool) -> ipc::CommunicationFailure {
    let mapped = rpc_failure(status, mutation);
    if mapped.outcome_unknown {
        failure("Outcome unknown. Refresh Project state and assignments before retrying.", true)
    } else {
        mapped
    }
}

fn project_lifecycle(project_uid: String, state: Option<i32>, expected: String) -> Result<ipc::ProjectLifecycle> {
    if project_uid != expected {
        return Err(invalid());
    }
    let state = match state.and_then(|value| roles::ProjectState::try_from(value).ok()) {
        Some(roles::ProjectState::Active) => "ACTIVE",
        Some(roles::ProjectState::Inactive) => "INACTIVE",
        None => return Err(invalid()),
    };
    Ok(ipc::ProjectLifecycle { project_uid, state: state.into() })
}

#[tauri::command]
pub async fn release_project_role(assignment_uid: String) -> Result<ipc::RoleAssignment> {
    let conn = connect().await?;
    let response = role_client(&conn).release_role(conn.request(roles::ReleaseRoleRequest {
        assignment_uid: uid(assignment_uid)?,
    })).await.map_err(|error| lifecycle_failure(error, true))?.into_inner();
    assignment(response.assignment.ok_or_else(invalid)?)
}

#[tauri::command]
pub async fn replace_project_role(role_uid: String, runtime_uid: String, expected_assignment_uid: String) -> Result<ipc::RoleAssignment> {
    let conn = connect().await?;
    let response = role_client(&conn).replace_role(conn.request(roles::ReplaceRoleRequest {
        project_role_uid: uid(role_uid)?, runtime_uid: uid(runtime_uid)?,
        expected_assignment_uid: uid(expected_assignment_uid)?,
    })).await.map_err(|error| lifecycle_failure(error, true))?.into_inner();
    assignment(response.assignment.ok_or_else(invalid)?)
}

#[tauri::command]
pub async fn get_project_lifecycle(project_uid: String) -> Result<ipc::ProjectLifecycle> {
    let conn = connect().await?;
    let expected = uid(project_uid)?;
    let response = role_client(&conn).get_project_lifecycle(conn.request(roles::GetProjectLifecycleRequest {
        project_uid: expected.clone(),
    })).await.map_err(|error| lifecycle_failure(error, false))?.into_inner();
    project_lifecycle(response.project_uid, response.state, expected)
}

#[tauri::command]
pub async fn deactivate_project(project_uid: String) -> Result<ipc::ProjectLifecycle> {
    let conn = connect().await?;
    let expected = uid(project_uid)?;
    let response = role_client(&conn).deactivate_project(conn.request(roles::DeactivateProjectRequest {
        project_uid: expected.clone(),
    })).await.map_err(|error| lifecycle_failure(error, true))?.into_inner();
    project_lifecycle(response.project_uid, response.state, expected)
}

#[tauri::command]
pub async fn reactivate_project(project_uid: String) -> Result<ipc::ProjectLifecycle> {
    let conn = connect().await?;
    let expected = uid(project_uid)?;
    let response = role_client(&conn).reactivate_project(conn.request(roles::ReactivateProjectRequest {
        project_uid: expected.clone(),
    })).await.map_err(|error| lifecycle_failure(error, true))?.into_inner();
    project_lifecycle(response.project_uid, response.state, expected)
}

fn changes_page(value: Option<wire::OwnerConversationChanges>, expected: &str) -> Result<ipc::ConversationChanges> {
    let page = value.ok_or_else(invalid)?;
    if page.project_uid != expected || page.next_cursor.is_empty() || page.next_cursor.len() > 100 {
        return Err(invalid());
    }
    Ok(ipc::ConversationChanges {
        project_uid: page.project_uid,
        entries: page.entries.into_iter().map(entry).collect::<Result<_>>()?,
        next_cursor: page.next_cursor, has_more: page.has_more,
    })
}

fn changes_failure(status: Status) -> ipc::CommunicationFailure {
    if status.code() == Code::FailedPrecondition {
        return failure("Conversation view changed; replay from an empty cursor.", false);
    }
    history_failure(status)
}

#[tauri::command]
pub async fn get_project_changes(project_uid: String, cursor: String, limit: u32) -> Result<ipc::ConversationChanges> {
    let conn = connect().await?;
    let project_uid = uid(project_uid)?;
    let response = communication_client(&conn).get_changes(conn.request(communication::GetChangesRequest {
        project_uid: project_uid.clone(), cursor, limit,
    })).await.map_err(changes_failure)?.into_inner();
    changes_page(response.page, &project_uid)
}

#[derive(Default)]
pub struct ConversationWatch(Mutex<WatchSlot>);

#[derive(Default)]
struct WatchSlot {
    generation: u64,
    cancel: Option<Box<dyn FnOnce() + Send>>,
}

async fn watch_one_page(
    project_uid: String, cursor: String, on_changes: IpcChannel<ipc::ConversationChanges>,
) -> Result<()> {
    let conn = connect().await?;
    let project_uid = uid(project_uid)?;
    let mut stream = communication_client(&conn).watch_changes(conn.request(communication::WatchChangesRequest {
        project_uid: project_uid.clone(), cursor, limit: 50,
    })).await.map_err(changes_failure)?.into_inner();
    let response = stream.message().await.map_err(changes_failure)?
        .ok_or_else(|| failure("Conversation watch closed; reconnect from the last applied cursor.", false))?;
    let page = changes_page(response.page, &project_uid)?;
    drop(stream);
    on_changes.send(page).map_err(|_| failure("Conversation page could not reach the selected view.", false))
}

#[tauri::command]
pub async fn watch_project_conversation(
    project_uid: String, cursor: String, on_changes: IpcChannel<ipc::ConversationChanges>,
    watch: State<'_, ConversationWatch>,
) -> Result<()> {
    let (generation, task) = {
        let mut slot = watch.0.lock().map_err(|_| invalid())?;
        if let Some(cancel) = slot.cancel.take() {
            cancel();
        }
        slot.generation = slot.generation.wrapping_add(1);
        let task = tauri::async_runtime::spawn(watch_one_page(project_uid, cursor, on_changes));
        let abort = task.inner().abort_handle();
        slot.cancel = Some(Box::new(move || abort.abort()));
        (slot.generation, task)
    };
    let result = task.await;
    let mut slot = watch.0.lock().map_err(|_| invalid())?;
    if slot.generation == generation {
        slot.cancel = None;
    }
    result.map_err(|_| failure("Conversation watch stopped.", false))?
}

#[tauri::command]
pub fn stop_project_conversation_watch(watch: State<'_, ConversationWatch>) -> Result<()> {
    let mut slot = watch.0.lock().map_err(|_| invalid())?;
    if let Some(cancel) = slot.cancel.take() {
        cancel();
    }
    Ok(())
}

#[tauri::command]
pub async fn get_project_participation(project_uid: String) -> Result<ipc::ParticipationView> {
    let conn = connect().await?;
    let response = role_client(&conn).get_participation(conn.request(roles::GetParticipationRequest {
        project_uid: uid(project_uid)?,
    })).await.map_err(|error| rpc_failure(error, false))?.into_inner();
    Ok(ipc::ParticipationView {
        project_uid: uid(response.project_uid)?,
        roles: response.roles.into_iter().map(role).collect::<Result<_>>()?,
        assignments: response.assignments.into_iter().map(assignment).collect::<Result<_>>()?,
    })
}

#[tauri::command]
pub async fn prepare_project_message(draft: ipc::MessageDraft) -> Result<ipc::Message> {
    let conn = connect().await?;
    let response = communication_client(&conn).prepare_message(conn.request(communication::PrepareMessageRequest {
        draft: Some(wire::MessageDraft {
            project_uid: uid(draft.project_uid)?, recipient: Some(wire_participant(draft.recipient)?),
            content: draft.content, reply_to_uid: draft.reply_to_uid.map(uid).transpose()?,
        }),
    })).await.map_err(|error| rpc_failure(error, false))?.into_inner();
    native_message(response.message.ok_or_else(invalid)?)
}

fn unconfirmed_submission() -> ipc::CommunicationFailure {
    failure("Outcome unknown. Refresh history or retry the original Message.", true)
}

fn submit_failure(status: Status) -> ipc::CommunicationFailure {
    // Only a known rejection establishes that this Submit was not accepted.
    let rejected = matches!(status.code(), Code::AlreadyExists | Code::InvalidArgument |
        Code::PermissionDenied | Code::Unauthenticated | Code::NotFound)
        || (status.code() == Code::ResourceExhausted && status.message() == "Concurrent RPC limit exceeded!");
    if rejected { rpc_failure(status, true) } else { unconfirmed_submission() }
}

fn submitted_envelope(value: Option<wire::Envelope>, submitted: &wire::Message) -> Result<ipc::Envelope> {
    if value.as_ref().and_then(|receipt| receipt.message.as_ref()) != Some(submitted) {
        return Err(unconfirmed_submission());
    }
    envelope(value).map_err(|_| unconfirmed_submission())
}

#[tauri::command]
pub async fn submit_project_message(message: ipc::Message) -> Result<ipc::Envelope> {
    let conn = connect().await?;
    let submitted = wire_message(message)?;
    let response = communication_client(&conn).submit_message(conn.request(communication::SubmitMessageRequest {
        message: Some(submitted.clone()),
    })).await.map_err(submit_failure)?.into_inner();
    submitted_envelope(response.envelope, &submitted)
}

#[tauri::command]
pub async fn get_project_conversation(project_uid: String, limit: u32) -> Result<Vec<ipc::OwnerJournalEntry>> {
    if !(1..=100).contains(&limit) {
        return Err(invalid());
    }
    let conn = connect().await?;
    let response = communication_client(&conn).get_conversation(conn.request(communication::GetConversationRequest {
        project_uid: uid(project_uid)?, limit,
    })).await.map_err(history_failure)?.into_inner();
    response.entries.into_iter().map(entry).collect()
}

#[tauri::command]
pub async fn mark_project_message_read(message_uid: String) -> Result<ipc::Envelope> {
    let conn = connect().await?;
    let response = communication_client(&conn).mark_read(conn.request(communication::MarkReadRequest {
        message_uid: uid(message_uid)?,
    })).await.map_err(|error| rpc_failure(error, true))?.into_inner();
    envelope(response.envelope)
}

/// MVP-05 native contract. B wires the protected Backend RPC and registers this
/// command with Tauri; no browser/Runtime authority or automatic retry is added.
#[tauri::command]
pub async fn request_project_message_retry(message_uid: String) -> Result<ipc::Envelope> {
    let conn = connect().await?;
    let response = communication_client(&conn).request_retry(conn.request(communication::RequestRetryRequest {
        message_uid: uid(message_uid)?,
    })).await.map_err(|error| {
        if error.code() == Code::FailedPrecondition {
            failure("This Message is not eligible for a safe retry. Refresh history for the current state.", false)
        } else {
            let result = rpc_failure(error, true);
            if result.outcome_unknown {
                failure("Delivery retry could not be confirmed. Refresh history before requesting it again.", true)
            } else {
                result
            }
        }
    })?.into_inner();
    envelope(response.envelope)
}

// Do not infer size or disclose an unrecognized upstream message from a status code alone.
#[cfg(test)]
mod tests {
    use super::{history_failure, rpc_failure, submit_failure, submitted_envelope, wire};
    use tonic::Status;

    #[test]
    fn history_distinguishes_capacity_size_and_unknown_exhaustion() {
        let busy = history_failure(Status::resource_exhausted("Concurrent RPC limit exceeded!"));
        assert_eq!(busy.detail, "The native Backend is busy. Try again.");
        assert!(!busy.outcome_unknown);

        for status in [
            Status::resource_exhausted("Response exceeds the limit; request fewer records"),
            Status::out_of_range("Error, decoded message length too large: found 16777217 bytes, the limit is: 16777216 bytes"),
        ] {
            let failure = history_failure(status);
            assert_eq!(failure.detail, "History exceeds the response limit. Request fewer records.");
            assert!(!failure.outcome_unknown);
        }

        let unknown = history_failure(Status::resource_exhausted("unrecognized upstream detail"));
        assert_eq!(unknown.detail, "The native Backend or Node reached a request limit. Try again.");
        assert!(!unknown.outcome_unknown);
    }

    #[test]
    fn submit_only_allows_new_preparation_after_definite_rejection() {
        assert!(!submit_failure(Status::already_exists("different Message")).outcome_unknown);
        for status in [
            Status::internal("response could not be decoded"),
            Status::resource_exhausted("unexpected response limit"),
            Status::unavailable("acknowledgement lost"),
        ] {
            assert!(submit_failure(status).outcome_unknown);
        }

        let message = wire::Message { uid: "original".into(), ..Default::default() };
        for response in [None, Some(wire::Envelope::default()), Some(wire::Envelope {
            message: Some(message.clone()), ..Default::default()
        })] {
            assert!(submitted_envelope(response, &message).unwrap_err().outcome_unknown);
        }
    }

    #[test]
    fn mutation_preserves_outcome_uncertainty_before_classifying_capacity() {
        let mut explicit = Status::resource_exhausted("Concurrent RPC limit exceeded!");
        explicit.metadata_mut().insert("lighthouse-outcome-unknown", "true".parse().unwrap());
        for status in [explicit, Status::unavailable("unconfirmed upstream operation")] {
            let failure = rpc_failure(status, true);
            assert!(failure.outcome_unknown);
            assert_eq!(failure.detail, "Outcome unknown. Refresh history or retry the original Message.");
        }
        let rejected = rpc_failure(Status::resource_exhausted("Concurrent RPC limit exceeded!"), true);
        assert!(!rejected.outcome_unknown);
    }
}
