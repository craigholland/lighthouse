"""Check the named eight-Message MVP demonstration using captured real Owner RPC values.

This is a bounded acceptance helper, not an Agent runner or source of authority.
The caller supplies fresh GetConversation/GetObservations results while all four
real adapters are running, plus their actual enrolled identities/retained contexts.
Synthetic inputs check this helper only; they do not establish live acceptance.
No provider, database, credentials, notifications or new production RPC is used.
"""

from collections.abc import Mapping, Sequence

from lighthouse.common.v1 import communication_pb2 as wire
from lighthouse.node.runtime.v1 import runtime_pb2 as runtime


def _require(condition: bool, detail: str) -> None:
    """Reject incomplete evidence using a fixed diagnostic without captured content."""
    if not condition:
        raise ValueError(detail)


def _submitted(entry, participant: tuple[str, str, str, str]) -> None:
    """Check original Runtime/assignment attribution, independent of recipient attempts."""
    _require(entry.HasField("submission") and
             (entry.submission.runtime_uid, entry.submission.role_assignment_uid) == (participant[0], participant[2]),
             "Submission does not match its expected Runtime and RoleAssignment")


def _received(entry, participant: tuple[str, str, str, str]) -> None:
    """Require positive READ and the expected retained host-context attribution."""
    envelope = entry.envelope
    _require(envelope.HasField("status") and envelope.status == wire.MESSAGE_STATUS_READ
             and envelope.HasField("delivered_datetime") and envelope.HasField("read_datetime"),
             "Runtime input lacks positive delivery/read evidence")
    _require(any((attempt.message_uid, attempt.runtime_uid, attempt.role_assignment_uid, attempt.host_context_ref)
                 == (envelope.message.uid, participant[0], participant[2], participant[3])
                 and attempt.correlation_uid for attempt in entry.attempts),
             "Recipient evidence does not match its Runtime, assignment and retained context")


def check_collaboration(
    entries: Sequence, observations: Sequence, *, project_uid: str,
    participants: Mapping[str, tuple[str, str, str, str]], owner_request_uid: str, owner_report: str,
) -> None:
    """Validate the scoped Owner→Lead→three participants→Lead→Owner collaboration.

    Args:
        entries: Actual OwnerJournalEntry values from a fresh native Owner history read.
        observations: Actual RuntimeOperationalView values from a contemporaneous Node query.
        project_uid: The disposable demonstration Project's retained identity.
        participants: codex_a/dot/codex_b/claude mapped to Runtime UID, ProjectRole
            UID, RoleAssignment UID and verified retained host-context reference.
        owner_request_uid: Original accepted Owner input, preserved across all forwards.
        owner_report: Exact small requested final report, known through the actual input.

    Raises:
        ValueError: A required participant, attribution, reply, milestone or connection
            is missing, or extra Messages make the bounded demonstration ambiguous.

    The caller separately records process liveness, exact source/platform, actual
    RPC capture time and cleanup. This function cannot prove how evidence was obtained.
    """
    keys = ("codex_a", "dot", "codex_b", "claude")
    _require(set(participants) == set(keys), "Four named Runtime participants are required")
    for position in range(4):
        _require(len({participants[key][position] for key in keys}) == 4
                 and all(participants[key][position] for key in keys),
                 "Runtime, role, assignment and retained context identities must be distinct")
    # Codex retains its raw app-server thread UID; Dot/Claude use adapter prefixes.
    for key, prefix in (("dot", "dot:"), ("claude", "claude:")):
        _require(participants[key][3].startswith(prefix), "Participant does not retain its expected host context")
    connected = {row.runtime_uid for row in observations
                 if row.HasField("connection_state") and row.connection_state == runtime.CONNECTION_STATE_CONNECTED}
    _require({participants[key][0] for key in keys} <= connected,
             "All four Runtimes must have current authenticated heartbeat-backed connections")
    by_uid = {entry.envelope.message.uid: entry for entry in entries}
    _require(len(entries) == len(by_uid) == 8, "The bounded collaboration requires exactly eight distinct Messages")
    _require(all(entry.envelope.message.project_uid == project_uid for entry in entries),
             "Every Message must belong to the demonstration Project")
    seed = by_uid.get(owner_request_uid)
    lead = participants["codex_a"]
    _require(seed is not None and seed.envelope.message.sender.WhichOneof("reference") == "owner"
             and seed.envelope.message.recipient.project_role_uid == lead[1] and not seed.HasField("submission"),
             "Original Owner input is missing or misattributed")
    _received(seed, lead)
    used = {owner_request_uid}

    def one(sender: str, recipient: str, reply_to: str):
        """Resolve exactly one expected role hop without filtering away extra traffic."""
        matches = [entry for entry in entries if entry.envelope.message.sender.project_role_uid == sender
                   and entry.envelope.message.recipient.project_role_uid == recipient
                   and entry.envelope.message.reply_to_uid == reply_to]
        _require(len(matches) == 1, "Expected exactly one attributable role request or reply")
        used.add(matches[0].envelope.message.uid)
        return matches[0]

    peer_read_times = []
    for key in keys[1:]:
        peer = participants[key]
        request = one(lead[1], peer[1], owner_request_uid)
        _submitted(request, lead)
        _received(request, peer)
        reply = one(peer[1], lead[1], request.envelope.message.uid)
        _submitted(reply, peer)
        _received(reply, lead)
        peer_read_times.append(reply.envelope.read_datetime.ToNanoseconds())
    final = [entry for entry in entries if entry.envelope.message.sender.project_role_uid == lead[1]
             and entry.envelope.message.recipient.WhichOneof("reference") == "owner"
             and entry.envelope.message.reply_to_uid == owner_request_uid
             and entry.envelope.message.content == owner_report]
    _require(len(final) == 1, "Lead must return exactly one requested report to the original Owner input")
    report = final[0]
    _submitted(report, lead)
    _require(report.envelope.message.HasField("created_datetime")
             and report.envelope.message.created_datetime.ToNanoseconds() >= max(peer_read_times),
             "Lead reported before consuming all three peer replies")
    _require(report.envelope.HasField("status") and report.envelope.status in (wire.MESSAGE_STATUS_DELIVERED, wire.MESSAGE_STATUS_READ)
             and report.envelope.HasField("delivered_datetime"), "Final Owner report is not durably delivered")
    used.add(report.envelope.message.uid)
    _require(used == set(by_uid), "Unexpected Messages cannot be ignored to claim collaboration success")
