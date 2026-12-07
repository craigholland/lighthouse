"""Generate Python/Rust bindings and round-trip a synthetic status without servers.

Run with Python 3.15+ after installing requirements-contracts.lock and putting
Buf 1.76.0 and Cargo on PATH. The check validates the schemas, compiles the
actual bindings, and keeps generated files and Rust build output temporary.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import grpc_tools


BUF_VERSION = "1.76.0"


def main() -> None:
    """Compile the current schemas and verify explicit zero-enum presence.

    Raises:
        RuntimeError: A required version or the schema inventory is invalid.
        subprocess.CalledProcessError: A lint, build or wire check fails.
    """
    if sys.version_info < (3, 15):
        raise RuntimeError("contract checks require Python 3.15+")
    argparse.ArgumentParser(description=__doc__).parse_args()
    root = Path(__file__).resolve().parents[1]
    protos = sorted((root / "proto").rglob("*.proto"))
    if not protos:
        raise RuntimeError("no Lighthouse Protobuf schemas found")

    buf_version = subprocess.check_output(["buf", "--version"], text=True).strip()
    if buf_version != BUF_VERSION:
        raise RuntimeError(f"contract checks require Buf {BUF_VERSION}, found {buf_version}")
    subprocess.run(["buf", "lint"], cwd=root, check=True)

    with tempfile.TemporaryDirectory(prefix="lighthouse-contracts-") as directory:
        output = Path(directory)
        descriptor = output / "contracts.pb"
        subprocess.run([
            sys.executable, "-E", "-m", "grpc_tools.protoc", f"-I{root / 'proto'}",
            f"-I{Path(grpc_tools.__file__).parent / '_proto'}",
            f"--python_out={output}", f"--grpc_python_out={output}",
            f"--descriptor_set_out={descriptor}", "--include_imports",
            *(str(path) for path in protos),
        ], check=True)
        # Run from the generated artifact root, as a consumer of build output.
        # Production packages and sys.path are never patched for this check.
        subprocess.run([sys.executable, "-E", "-c", "\n".join([
            "from lighthouse.backend.registry.v1 import registry_pb2, registry_pb2_grpc",
            "from lighthouse.backend.runtime_credentials.v1 import runtime_credentials_pb2, runtime_credentials_pb2_grpc",
            "from lighthouse.node.administration.v1 import administration_pb2 as api",
            "from lighthouse.node.administration.v1 import administration_pb2_grpc",
            "from lighthouse.node.runtime.v1 import runtime_pb2, runtime_pb2_grpc",
            "from lighthouse.common.v1 import communication_pb2 as comm",
            "from lighthouse.node.messaging.v1 import messaging_pb2, messaging_pb2_grpc",
            "from lighthouse.backend.communications.v1 import communications_pb2",
            "from lighthouse.backend.node_administration.v1 import node_administration_pb2",
            "from lighthouse.common.v1 import node_pb2",
            "from lighthouse.backend.desktop.v1 import desktop_pb2",
            "from lighthouse.backend.projects.v1 import projects_pb2, projects_pb2_grpc",
            "from lighthouse.backend.participation.v1 import participation_pb2, participation_pb2_grpc",
            "from lighthouse.backend.communications.v1 import communications_pb2, communications_pb2_grpc",
            "report = messaging_pb2.ReportOutcomeRequest(offer_count=1, outcome=comm.HANDOFF_OUTCOME_UNCERTAIN)",
            "assert report.HasField('outcome') and report.outcome == 0",
            "assert messaging_pb2.TakeNextRequest(idempotent_acceptance=True).idempotent_acceptance",
            "assert messaging_pb2.TakeNextRequest(host_context_ref='fixture-context').host_context_ref == 'fixture-context'",
            "assert 'RequestRetry' in communications_pb2.DESCRIPTOR.services_by_name['CommunicationsService'].methods_by_name",
            "assert 'ReportOutcome' in messaging_pb2.DESCRIPTOR.services_by_name['RuntimeMessagingService'].methods_by_name",
            "assert 'ClearRuntimeAuthority' in api.DESCRIPTOR.services_by_name['NodeAdministrationService'].methods_by_name",
            "clear = api.ClearRuntimeAuthorityRequest(runtime_uid='fixture')",
            "clear.suspended_datetime.seconds = 1",
            "assert clear.HasField('suspended_datetime')",
            "assert 'RetireRuntime' in registry_pb2.DESCRIPTOR.services_by_name['RegistryService'].methods_by_name",
            "assert 'ReplaceRole' in participation_pb2.DESCRIPTOR.services_by_name['ProjectParticipationService'].methods_by_name",
            "assert 'ReactivateProject' in participation_pb2.DESCRIPTOR.services_by_name['ProjectParticipationService'].methods_by_name",
            "state = participation_pb2.GetProjectLifecycleResponse(state=participation_pb2.PROJECT_STATE_ACTIVE)",
            "assert state.HasField('state') and state.state == 0",
            "query = projects_pb2.ListProjectsRequest()",
            "assert not query.HasField('state')",
            "query.state = participation_pb2.PROJECT_STATE_ACTIVE",
            "assert query.HasField('state') and query.state == 0",
            "project = desktop_pb2.Project(uid='00000000-0000-4000-8000-000000000003', repo_account_uid='00000000-0000-4000-8000-000000000004', github_repository_id=9007199254740993, state=participation_pb2.PROJECT_STATE_ACTIVE)",
            "open('project.pb', 'wb').write(project.SerializeToString())",
            "assert len(comm.MessageStatus.DESCRIPTOR.values) == 3",
            "assert 'SetMode' in node_administration_pb2.DESCRIPTOR.services_by_name['NodeAdministrationService'].methods_by_name",
            "mode = api.SetModeRequest(desired_mode=api.NODE_AVAILABILITY_ENABLED)",
            "assert mode.HasField('desired_mode') and mode.desired_mode == 0",
            "report = runtime_pb2.ReportObservationRequest(state=node_pb2.OPERATIONAL_STATE_UNKNOWN, source=node_pb2.OBSERVATION_SOURCE_RUNTIME_REPORTED)",
            "assert report.HasField('state') and report.HasField('source')",
            "assert messaging_pb2.DESCRIPTOR.services_by_name['OwnerCommunicationsService'].methods_by_name['WatchOwnerChanges'].server_streaming",
            "assert communications_pb2.DESCRIPTOR.services_by_name['CommunicationsService'].methods_by_name['WatchChanges'].server_streaming",
            "assert set(messaging_pb2.GetChangesResponse.DESCRIPTOR.fields_by_name) == {'project_uid', 'messages', 'next_cursor', 'has_more'}",
            "value = api.GetStatusResponse(desired_mode=api.NODE_AVAILABILITY_ENABLED, detail='contract preview')",
            "value.node.uid = '00000000-0000-4000-8000-000000000001'",
            "value.node.machine_uid = '00000000-0000-4000-8000-000000000002'",
            "assert value.HasField('desired_mode')",
            "open('status.pb', 'wb').write(value.SerializeToString())",
            "envelope = comm.Envelope(status=comm.MESSAGE_STATUS_PENDING)",
            "envelope.message.uid = '00000000-0000-4000-8000-000000000003'",
            "envelope.message.project_uid = '00000000-0000-4000-8000-000000000004'",
            "envelope.message.sender.owner.SetInParent()",
            "envelope.message.recipient.project_role_uid = '00000000-0000-4000-8000-000000000005'",
            "envelope.message.content = 'Synthetic contract fixture, no Agent delivery'",
            "envelope.message.created_datetime.seconds = 1",
            "envelope.accepted_datetime.seconds = 2",
            "open('message.pb', 'wb').write(envelope.SerializeToString())",
        ])], cwd=output, check=True)
        environment = os.environ.copy()
        environment["LIGHTHOUSE_CONTRACT_DESCRIPTOR"] = str(descriptor)
        subprocess.run([
            "cargo", "run", "--locked",
            "--manifest-path", str(root / "tools/contract-smoke/Cargo.toml"),
            "--target-dir", str(output / "target"),
            "--", str(output / "status.pb"), str(output / "roundtrip.pb"),
        ], cwd=root, env=environment, check=True)
        subprocess.run([sys.executable, "-E", "-c", "\n".join([
            "from lighthouse.node.administration.v1 import administration_pb2 as api",
            "from lighthouse.common.v1 import communication_pb2 as comm",
            "from lighthouse.backend.desktop.v1 import desktop_pb2",
            "value = api.GetStatusResponse.FromString(open('roundtrip.pb', 'rb').read())",
            "assert value.HasField('desired_mode') and value.desired_mode == api.NODE_AVAILABILITY_ENABLED",
            "assert value.node.uid == '00000000-0000-4000-8000-000000000001'",
            "assert value.node.machine_uid == '00000000-0000-4000-8000-000000000002'",
            "assert not (value.ready or value.postgres_ready or value.redis_ready)",
            "envelope = comm.Envelope.FromString(open('message-roundtrip.pb', 'rb').read())",
            "assert envelope.HasField('status') and envelope.status == comm.MESSAGE_STATUS_PENDING",
            "assert envelope.message.sender.WhichOneof('reference') == 'owner'",
            "assert envelope.message.uid == '00000000-0000-4000-8000-000000000003'",
            "assert envelope.message.recipient.project_role_uid == '00000000-0000-4000-8000-000000000005'",
            "project = desktop_pb2.Project.FromString(open('project-roundtrip.pb', 'rb').read())",
            "assert project.github_repository_id == 9007199254740993 and project.HasField('state') and project.state == 0",
            "print('Python -> Rust -> Python wire check passed; no live readiness claimed')",
        ])], cwd=output, check=True)


if __name__ == "__main__":
    main()
