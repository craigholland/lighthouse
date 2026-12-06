"""Generate gRPC Python bindings and the descriptor used by the native build."""

import argparse
from pathlib import Path
import subprocess
import sys

import grpc_tools


def main() -> None:
    """Generate from versioned schemas using the locked protoc toolchain."""
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python-out", type=Path, default=root)
    parser.add_argument("--descriptor", type=Path, required=True)
    args = parser.parse_args()
    proto = root / "proto"
    subprocess.run([
        sys.executable, "-E", "-m", "grpc_tools.protoc", f"-I{proto}",
        f"-I{Path(grpc_tools.__file__).parent / '_proto'}",
        f"--python_out={args.python_out}", f"--grpc_python_out={args.python_out}",
        f"--descriptor_set_out={args.descriptor}", "--include_imports",
        *(str(path) for path in sorted(proto.rglob("*.proto"))),
    ], check=True)


if __name__ == "__main__":
    main()
