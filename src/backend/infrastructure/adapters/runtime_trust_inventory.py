"""Read the operator-owned public trust inventory without changing it."""

import os
from pathlib import Path
import stat

from src.backend.domain.errors.owner_security import OwnerRecoveryRequiredError
from src.backend.domain.runtime_trust_inventory import INVENTORY_MAX_BYTES, RuntimeTrustInventory
from src.backend.services.models.runtime_trust_inventory import parse_inventory


class ProtectedRuntimeTrustFile:
    """Read exactly the configured held inventory file through the protected mount."""

    def __init__(self, path: Path) -> None:
        """Bind a trusted directory location with no request-controlled path."""
        if not path.is_absolute():
            raise ValueError("Runtime trust path must be absolute")
        self._path = path

    def read(self) -> tuple[RuntimeTrustInventory,str]:
        """Use the inventory's exact bytes and digest, and hold on any malformed input."""
        flags = os.O_RDONLY | getattr(os,"O_BINARY",0) | getattr(os,"O_NONBLOCK",0) | getattr(os,"O_NOFOLLOW",0)
        try:
            with open(self._path,"rb",opener=lambda path,_: os.open(path,flags)) as stream:
                current = os.fstat(stream.fileno())
                if not stat.S_ISREG(current.st_mode) or not 0<current.st_size<=INVENTORY_MAX_BYTES:
                    raise ValueError
                payload = stream.read(INVENTORY_MAX_BYTES+1)
                if len(payload)!=current.st_size:
                    raise ValueError
            return parse_inventory(payload)
        except (OSError,ValueError,RecursionError):
            raise OwnerRecoveryRequiredError() from None
