"""Generate Python/Rust bindings and round-trip a synthetic status without servers.

Run with Python 3.15+ after installing requirements-contracts.lock. Bindings and
fixtures remain temporary build output; authored application imports are not
rewritten and no PYTHONPATH is configured. Buf lint/breaking are separate schema
checks; this script checks the actual language generators and wire agreement.
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import grpc_tools


def main() -> None:
    """Compile the current schemas and verify explicit zero-enum presence.

    Raises:
        RuntimeError: The selected interpreter is below the mandatory baseline.
        CalledProcessError: A generator, Rust build or round-trip check fails.
    """
    if sys.version_info < (3, 15):
        raise RuntimeError("contract checks require Python 3.15+")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bootstrap-lock", action="store_true", help="resolve the initial Rust smoke lock once")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    protos = sorted((root / "proto").rglob("*.proto"))
    with tempfile.TemporaryDirectory(prefix="lighthouse-contracts-") as directory:
        output = Path(directory)
        descriptor = output / "contracts.pb"
        subprocess.run([
            sys.executable, "-m", "grpc_tools.protoc", f"-I{root / 'proto'}",
            f"-I{Path(grpc_tools.__file__).parent / '_proto'}",
            f"--python_out={output}", f"--grpc_python_out={output}",
            f"--descriptor_set_out={descriptor}", "--include_imports",
            *(str(path) for path in protos),
        ], check=True)
        # Run from the generated artifact root, as a consumer of build output.
        # Production packages and sys.path are never patched for this check.
        subprocess.run([sys.executable, "-c", "\n".join([
            "from lighthouse.backend.registry.v1 import registry_pb2, registry_pb2_grpc",
            "from lighthouse.backend.runtime_credentials.v1 import runtime_credentials_pb2, runtime_credentials_pb2_grpc",
            "from lighthouse.node.administration.v1 import administration_pb2 as api",
            "from lighthouse.node.administration.v1 import administration_pb2_grpc",
            "value = api.GetStatusResponse(desired_mode=api.NODE_AVAILABILITY_ENABLED, detail='contract preview')",
            "value.node.uid = '00000000-0000-4000-8000-000000000001'",
            "value.node.machine_uid = '00000000-0000-4000-8000-000000000002'",
            "assert value.HasField('desired_mode')",
            "open('status.pb', 'wb').write(value.SerializeToString())",
        ])], cwd=output, check=True)
        environment = os.environ.copy()
        environment["LIGHTHOUSE_CONTRACT_DESCRIPTOR"] = str(descriptor)
        command = ["cargo", "run", "--manifest-path", str(root / "tools/contract-smoke/Cargo.toml")]
        if not args.bootstrap_lock:
            command.append("--locked")
        command += ["--", str(output / "status.pb"), str(output / "roundtrip.pb")]
        subprocess.run(command, env=environment, check=True)
        subprocess.run([sys.executable, "-c", "\n".join([
            "from lighthouse.node.administration.v1 import administration_pb2 as api",
            "value = api.GetStatusResponse.FromString(open('roundtrip.pb', 'rb').read())",
            "assert value.HasField('desired_mode') and value.desired_mode == api.NODE_AVAILABILITY_ENABLED",
            "assert value.node.uid == '00000000-0000-4000-8000-000000000001'",
            "assert value.node.machine_uid == '00000000-0000-4000-8000-000000000002'",
            "assert not (value.ready or value.postgres_ready or value.redis_ready)",
            "print('Python -> Rust -> Python wire check passed; no live readiness claimed')",
        ])], cwd=output, check=True)


if __name__ == "__main__":
    main()
