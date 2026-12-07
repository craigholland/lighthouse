"""Provision one new Fernet key in an existing operator-protected directory."""

import argparse
import os
from pathlib import Path

from cryptography.fernet import Fernet


def provision(path: Path) -> None:
    """Create a new private file exclusively; never replace or display a key."""
    parent = path.parent.stat()
    if os.name == "posix" and (parent.st_uid != os.geteuid() or parent.st_mode & 0o077):
        raise ValueError("Key parent must be owned by the operator and private")
    # On Windows the operator must prepare a private, inheritable parent ACL.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(Fernet.generate_key() + b"\n")
        stream.flush()
        os.fsync(stream.fileno())


def main() -> None:
    """Report provisioning success without outputting key bytes or private paths."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key_file", type=Path, help="New file in an existing private directory")
    arguments = parser.parse_args()
    try:
        provision(arguments.key_file)
    except (OSError, ValueError):
        parser.exit(1, "Could not provision a new key in the protected directory. No existing key was replaced.\n")
    print("Installation key provisioned.")


if __name__ == "__main__":
    main()
