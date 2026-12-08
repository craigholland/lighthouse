//! Native IPC whitelist for the first Owner conversation and role administration.
//! Rust translates verified Backend wire values; no Node/Redis access or credentials.

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(tag = "kind", rename_all = "SCREAMING_SNAKE_CASE", deny_unknown_fields)]
pub enum Participant {
    Owner,
    ProjectRole { project_role_uid: String },
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct MessageDraft {
    pub project_uid: String,
    pub recipient: Participant,
    pub content: String,
    pub reply_to_uid: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Message {
    pub uid: String,
    pub project_uid: String,
    pub sender: Participant,
    pub recipient: Participant,
    pub content: String,
    /// Timezone-aware UTC rendered as RFC3339; allocated by Node preparation.
    pub created_datetime: String,
    pub reply_to_uid: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum MessageStatus {
    Pending,
    Delivered,
    Read,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct Envelope {
    pub message: Message,
    pub status: MessageStatus,
    pub accepted_datetime: String,
    pub delivered_datetime: Option<String>,
    pub read_datetime: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct ProjectRole {
    pub uid: String,
    pub project_uid: String,
    pub name: String,
    pub description: String,
    pub responsibilities: Vec<String>,
    pub permissions: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProjectRoleCreate {
    pub project_uid: String,
    pub name: String,
    pub description: String,
    pub responsibilities: Vec<String>,
    pub permissions: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct RoleAssignment {
    pub uid: String,
    pub project_role_uid: String,
    pub runtime_uid: String,
    pub assigned_datetime: String,
    pub released_datetime: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct ParticipationView {
    pub project_uid: String,
    pub roles: Vec<ProjectRole>,
    pub assignments: Vec<RoleAssignment>,
}

/// Owner lifecycle projection; state never changes repository identity.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct ProjectLifecycle {
    pub project_uid: String,
    pub state: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct SubmissionAttribution {
    pub runtime_uid: String,
    pub role_assignment_uid: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct DeliveryAttribution {
    pub message_uid: String,
    pub runtime_uid: String,
    pub role_assignment_uid: String,
    pub correlation_uid: String,
    pub started_datetime: String,
    pub acknowledgement_allowed: bool,
    pub offer_count: u32,
    pub outcome: Option<String>,
    pub retry_after_datetime: Option<String>,
    pub retry_requested: bool,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct OwnerJournalEntry {
    pub envelope: Envelope,
    pub submission: Option<SubmissionAttribution>,
    pub attempts: Vec<DeliveryAttribution>,
    pub diagnostic: String,
}

#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize)]
pub struct CommunicationFailure {
    /// Sanitized explanation, without transport configuration or credentials.
    pub detail: String,
    /// Preserve the complete prepared Message for inspection/identical retry.
    pub outcome_unknown: bool,
}

/// Owner latest-record upserts; apply all entries before advancing the cursor.
#[derive(Debug, Clone, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub struct ConversationChanges {
    pub project_uid: String,
    pub entries: Vec<OwnerJournalEntry>,
    pub next_cursor: String,
    pub has_more: bool,
}
