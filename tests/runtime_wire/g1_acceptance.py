"""Run finite, synthetic G1 fault cases through the disposable Caddy topology.

No Agent, installed application, deployed credential or host setting is an
input. Each invocation owns one fixture, 120-second setup, a 180-second case
ceiling and independently verified 60-second cleanup. Unexpected results stop
the invocation; this module never retries an entire case.
"""

import argparse
import asyncio
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
from threading import Event
from time import monotonic, sleep
from uuid import UUID, uuid4, uuid5

from tests.runtime_wire.capacity import FixturePresenceLimited, warm_clients
from tests.runtime_wire.run import firewall_scope, run_bounded_capacity
from tests.runtime_wire.bounds import OwnedSockets, remaining, run_lanes


def state(stack, client, deadline):
    """Read only sequence, lease and public proof identities from this fixture."""
    return stack.admin("closure-state", {"runtime_uid":client.facts["runtime_uid"]}, deadline=deadline)


def child(parent):
    """Name the original intent's first recovery without creating a new mutation."""
    return parent | {"purpose":"heartbeat_recovery", "recovery_number":1,
                     "recovery_uid":str(uuid5(UUID(parent["intent_uid"]), "lighthouse-presence-recovery-v1:1"))}


def write(parent, proof, observation=None):
    """Construct the ordinary bounded synthetic observation for its exact sample."""
    number = parent["proposed_sequence"]
    def dimension(value):
        return {"sample_uid":str(uuid4()), "sequence":number, "age_ms":0, "source":"adapter_observed",
                "value":value, "inference":None, "diagnostic_code":None}
    sample = observation or {
        "sample_uid":parent["sample_uid"], "sequence":number, "observer_generation_uid":str(uuid4()),
        "context_generation_uid":None, "context_generation_source":"unknown", "adapter_version":"capacity",
        "environment_fingerprint":"b"*64, "manifest_revision_uid":None, "capability_proposals":[], "technical_reports":[],
        "connector_health":dimension("healthy"), "context_availability":dimension("available"),
        "operational_state":dimension("idle"),
    }
    return {key:value for key,value in parent.items() if key != "sample_uid"} | {
        "challenge_uid":proof["challenge_uid"], "observation":sample}


def expect_loss(action):
    """Require an incomplete HTTP exchange, not an ordinary denial or fake result."""
    from http.client import HTTPException
    try:
        action()
    except (HTTPException, OSError):
        return
    raise AssertionError("Armed synthetic wire loss was not observed")


def expect_denied(action):
    """Require the explicit current-authority rejection and expose no request data."""
    try:
        action()
    except AssertionError as error:
        if "status 401 (runtime_proof_rejected)" in str(error):
            return
        raise
    raise AssertionError("Obsolete Runtime authority was accepted")


def wire_faults(stack, targets, deadline):
    """Prove before/after-commit ordering and revocation on an established TLS channel."""
    clients = warm_clients(stack, targets, 3, "runtime-pass3-fixture.invalid", reuse=True)
    before, after, revoked = clients

    def arm(client, stage):
        assert stack.admin("closure-fault", {"runtime_uid":client.facts["runtime_uid"], "stage":stage},
                           deadline=deadline)["armed"]

    original = state(stack, before, deadline)
    parent = before.parent()
    proof = before.post("/runtime/v1/challenges", parent)
    mutation = write(parent, proof)
    arm(before, "before-heartbeat")
    expect_loss(lambda: before.post("/runtime/v1/heartbeats", mutation, proof))
    assert state(stack, before, deadline)["sequence"] == 0
    recovery = child(parent)
    arm(before, "after-recovery-issuance")
    expect_loss(lambda: before.post("/runtime/v1/challenges", recovery))
    committed_child = state(stack, before, deadline)
    recovered_proof = before.post("/runtime/v1/challenges", recovery)
    assert recovered_proof["challenge_uid"] in committed_child["proof_uids"]
    assert state(stack, before, deadline) == committed_child
    result = before.post("/runtime/v1/heartbeats/recover", recovery | {
        "challenge_uid":recovered_proof["challenge_uid"]}, recovered_proof)
    assert result["outcome"] == "not_accepted" and result["receipt"] is None
    expect_denied(lambda: before.post("/runtime/v1/heartbeats", mutation, proof))
    settled = state(stack, before, deadline)
    assert settled["sequence"] == 0 and settled["closed"] == 1 and settled["lease"] == original["lease"]

    parent = after.parent()
    proof = after.post("/runtime/v1/challenges", parent)
    arm(after, "after-heartbeat")
    expect_loss(lambda: after.post("/runtime/v1/heartbeats", write(parent, proof), proof))
    committed = state(stack, after, deadline)
    assert committed["sequence"] == 1
    recovery = child(parent)
    recovered_proof = after.post("/runtime/v1/challenges", recovery)
    result = after.post("/runtime/v1/heartbeats/recover", recovery | {
        "challenge_uid":recovered_proof["challenge_uid"]}, recovered_proof)
    assert result["outcome"] == "accepted" and result["receipt"]["sequence"] == 1
    assert datetime.fromisoformat(result["receipt"]["current_lease_expires_at"]) == datetime.fromisoformat(committed["lease"])
    assert state(stack, after, deadline)["lease"] == committed["lease"]
    after.sequence = 1
    after.legacy_inspect(deadline)

    revoked.pulse(False, hard_deadline=deadline)
    assert revoked.connection.sock is not None
    reused = revoked.reused_requests
    assert stack.admin("closure-revoke", {"certificate_uid":revoked.facts["machine_certificate_uid"]},
                       deadline=deadline)["revoked"]
    expect_denied(lambda: revoked.post("/runtime/v1/challenges", revoked.parent()))
    assert revoked.reused_requests == reused + 1
    after.pulse(False, hard_deadline=deadline)
    after.legacy_inspect(deadline)
    print(json.dumps({"g1_case":"wire", "complete":True, "precommit_not_accepted":True,
                      "lost_recovery_issuance_exact":True, "postcommit_original_receipt":True,
                      "established_tls_revocation_denied":True, "unrelated_control":True}), flush=True)


def saturation(stack, targets, deadline):
    """Fill actual issuance allowance with signed traffic and observe sibling expiry."""
    sockets = OwnedSockets()
    clients = warm_clients(stack, targets, 27, "runtime-pass3-fixture.invalid", reuse=True)
    noisy, victim, legacy = clients[:25], clients[25], clients[26]
    # run_lanes always closes its socket registry, including on success. Only
    # the completed noisy lanes belong to it; later control traffic does not.
    for client in noisy:
        client.owned = client.connection.owned = sockets
    assert len({item.fingerprint for item in clients}) == 1
    initial = state(stack, victim, deadline)
    legacy.pulse(False, hard_deadline=deadline)
    stop = Event()
    def fill(client, count):
        for _ in range(count):
            if stop.is_set():
                return
            try:
                client.pulse(True, hard_deadline=deadline)
            except BaseException:
                stop.set()
                raise
    actions = [lambda client=client,index=index: fill(client, 14 if index == 24 else 15)
               for index,client in enumerate(noisy)]
    error, unfinished = run_lanes(actions, deadline, stop, sockets.cancel)
    if error is not None:
        raise error
    assert unfinished == 0
    legacy.pulse(False, hard_deadline=deadline)
    counts = stack.admin("capacity-counts", {}, deadline=deadline)
    assert counts["issuance_high_water"] == 750
    try:
        victim.post("/runtime/v1/challenges", victim.parent())
    except FixturePresenceLimited:
        pass
    else:
        raise AssertionError("Saturated sibling received a fresh presence challenge")
    print(json.dumps({"saturation_stage":"window_full_sibling_denied", "real_issuances":750}), flush=True)
    inspections = 0
    expiry = datetime.fromisoformat(initial["lease"])
    while datetime.now(UTC) <= expiry:
        remaining(deadline, 8)
        legacy.legacy_inspect(deadline)
        inspections += 1
        sleep(min(5, max(.05, (expiry-datetime.now(UTC)).total_seconds()+.05)))
    # The intentional missed-heartbeat interval may outlive the edge's idle
    # keep-alive. The terminal authorization assertion uses a fresh fixed-origin
    # TLS channel; a stale-socket error must never count as a security denial.
    victim.close()
    expect_denied(lambda: victim.post("/runtime/v1/challenges", victim.parent()))
    legacy.legacy_inspect(deadline)
    assert state(stack, victim, deadline)["lease"] == initial["lease"]
    print(json.dumps({"g1_case":"saturation", "complete":True, "real_issuances":750,
                      "noisy_runtimes":25, "total_runtimes":27,
                      "sibling_429":True, "expired_without_grace":True,
                      "legacy_inspections":inspections+1}), flush=True)


def connector(stack, targets, deadline):
    """Combine the real blocked Windows observer with signed PG/Caddy lease pulses."""
    from src.backend.infrastructure.adapters.windows.metadata_observer import WindowsCodexMetadataObserver
    from src.backend.services.runtime_connector import AutonomousRuntimeConnector
    from tests.test_windows_metadata_observer import _FIXTURE
    from tests.test_windows_runtime_journal import _LOCK_DOWN

    client, = warm_clients(stack, targets, 1, "runtime-pass3-fixture.invalid", reuse=True)
    root = stack.workspace / "observer"
    root.mkdir()
    subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", _LOCK_DOWN],
        env=os.environ | {"LIGHTHOUSE_FIXTURE_DIRECTORY":str(root)}, check=True, capture_output=True,
        timeout=remaining(deadline,10), creationflags=subprocess.CREATE_NO_WINDOW)

    async def exercise():
        stop, enough = asyncio.Event(), asyncio.Event()
        samples = []
        class Pulse:
            async def next_envelope(self, *, deadline):
                return client.sequence + 1

            async def send(self, envelope, *, deadline):
                parent = client.parent() | {"sample_uid":str(envelope.sample_uid)}
                proof = await asyncio.to_thread(client.post, "/runtime/v1/challenges", parent)
                result = await asyncio.to_thread(client.post, "/runtime/v1/heartbeats",
                    write(parent, proof, envelope.model_dump(mode="json")), proof)
                client.sequence = result["sequence"]
                samples.append(envelope)
                if len(samples) >= 3:
                    enough.set()

            async def close(self, *, deadline):
                client.close()

        shell = Path(shutil.which("pwsh")).resolve()
        context = uuid4()
        tag = "codex/0.171.0-alpha.13.2 (synthetic)"
        peer = await asyncio.create_subprocess_exec(str(shell), "-NoProfile", "-NonInteractive", "-Command", _FIXTURE,
            env=os.environ | {"LIGHTHOUSE_OBSERVER_FIXTURE":str(Path(__file__).with_name("ObserverFixture.cs")),
                "LIGHTHOUSE_OBSERVER_SOCKET":str(root/"owned.sock"), "LIGHTHOUSE_OBSERVER_CONTEXT":str(context),
                "LIGHTHOUSE_OBSERVER_AGENT":tag, "LIGHTHOUSE_OBSERVER_MODE":"hang"},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW)
        task = None
        try:
            assert (await asyncio.wait_for(peer.stdout.readline(),10)).strip() == b"ready"
            observer = WindowsCodexMetadataObserver(shell, root/"owned.sock", context,
                schema_digest="6207620bfd8e98a03a36330ed5e416b551086b91202f93a3759a937065bf2ca7",
                expected_user_agent=tag)
            worker = AutonomousRuntimeConnector(observer, Pulse(), adapter_version="capacity",
                environment_fingerprint="b"*64, interval=1, timeout=2)
            task = asyncio.create_task(worker.run(stop))
            await asyncio.wait_for(enough.wait(), 10)
            stop.set()
            await asyncio.wait_for(task, 8)
            assert peer.returncode is None, "Observer cleanup terminated the independent host stand-in"
            assert all(sample.context_generation_uid is None and sample.context_availability.value.value == "unknown"
                       for sample in samples)
            persisted = state(stack, client, deadline)
            assert persisted["sequence"] >= 3
            assert datetime.fromisoformat(persisted["lease"]) > datetime.now(UTC)
            print(json.dumps({"g1_case":"connector", "complete":True, "signed_pulses":len(samples),
                              "native_observer_blocked":True, "lease_live":True,
                              "desktop_required":False, "unowned_host_alive":True}), flush=True)
        finally:
            stop.set()
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            peer.stdin.close()
            try:
                await asyncio.wait_for(peer.wait(), 3)
            except TimeoutError:
                peer.kill()
                await asyncio.wait_for(peer.wait(), 3)
    asyncio.run(exercise())


def journaled(stack, targets, deadline):
    """Run the maintained protected Windows client and independent Linux control."""
    stack.run_clients(targets)
    remaining(deadline, 8)
    print(json.dumps({"g1_case":"journaled", "complete":True, "native_protected_client":True,
                      "lost_session_replies":4, "lost_heartbeat_reply":1,
                      "superseded_original_receipt":True}), flush=True)


def main():
    """Require a named synthetic case and existing isolated image/dependency inputs."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distribution", required=True)
    parser.add_argument("--python-image", required=True)
    parser.add_argument("--deps", type=Path, required=True)
    parser.add_argument("--case", choices=("wire", "saturation", "connector", "journaled"), required=True)
    args = parser.parse_args()
    args.native_helper = args.capacity_diagnostic = False
    args.journaled_client = args.case == "journaled"
    args.capacity, args.capacity_seconds = 5, 120
    args.capacity_certificates = "shared" if args.case in ("saturation", "journaled") else "separate"
    args.capacity_starts, args.capacity_reuse_tls = "phased", True
    run_bounded_capacity(args, firewall_scope(), exercise={
        "wire":wire_faults, "saturation":saturation, "connector":connector, "journaled":journaled}[args.case])


if __name__ == "__main__":
    main()
