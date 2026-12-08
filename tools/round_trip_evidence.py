"""Allowlisted evidence shared by the disposable Claude and Dot round trips."""

from contextlib import suppress
from datetime import UTC, datetime
import json
import re

from tools import round_trip_fixture as f


_READ = f.common.MESSAGE_STATUS_READ


def _write(folder, name, value):
    """Persist only caller-projected nonsecret fixture metadata."""
    (folder / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def _markers(path):
    """Return only verified adapter identifiers and fixture-defined marker lines."""
    pattern = (r"(?:Dedicated (?:Claude|Codex) context|Confirmed input acceptance|Receipt cut)"
               r": [a-f0-9-]{36}|Fresh Claude Runtime authentication: [a-f0-9-]{36}|Node heartbeat renewed while input SDK turn pending"
               r"|History-only reoffer: [a-f0-9-]{36} query_count_delta=0 exact_retained_inputs=1")
    with suppress(OSError):
        return [line for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
                if re.fullmatch(pattern, line)]
    return []


def _snapshot(folder, root, label, messages, project, md):
    """Save latest journal identifiers and accepted scope without storing message text."""
    entries = {e.envelope.message.uid: e for e in f._history(messages, project, md)}
    rows = [{
        "uid": uid, "reply_to": e.envelope.message.reply_to_uid,
        "status": f.common.MessageStatus.Name(e.envelope.status),
        "delivered_utc": e.envelope.delivered_datetime.ToJsonString() if e.envelope.HasField("delivered_datetime") else None,
        "read_utc": e.envelope.read_datetime.ToJsonString() if e.envelope.HasField("read_datetime") else None,
        "submission": [e.submission.runtime_uid, e.submission.role_assignment_uid] if e.HasField("submission") else None,
        "attempts": [[a.runtime_uid, a.role_assignment_uid, a.correlation_uid, a.offer_count] for a in e.attempts],
    } for uid, e in entries.items()]
    _write(folder, label, {"time": datetime.now(UTC).isoformat(), "journal": rows, "markers": {
        name: _markers(root / f"{name}.log") for name in ("claude", "codex", "resumed")
    }})
    return entries


def _read(e, recipient):
    """Check READ and exact Runtime/role-assignment evidence."""
    return (e is not None and e.envelope.status == _READ and e.envelope.HasField("delivered_datetime")
            and e.envelope.HasField("read_datetime") and len(e.attempts) == 1
            and (e.attempts[0].runtime_uid, e.attempts[0].role_assignment_uid) == (recipient[0], recipient[2]))


def _reply(e, original, sender, content, role=None):
    """Check exact content, correlation to the source message, and role attribution."""
    msg = e.envelope.message
    addressed = (msg.recipient.WhichOneof("reference") == "owner" if role is None
                 else msg.recipient.project_role_uid == role)
    return (addressed and msg.reply_to_uid == original and msg.content == content and
            (e.submission.runtime_uid, e.submission.role_assignment_uid) == (sender[0], sender[2]))
