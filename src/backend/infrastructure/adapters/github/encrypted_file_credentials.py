"""Retain GitHub token pairs in a private, Backend-owned encrypted directory."""

import json
import math
import os
from pathlib import Path
import stat
import tempfile
from threading import Lock
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken

from src.backend.domain.errors import messages as error_messages
from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import GithubTokens
from src.backend.infrastructure.configuration import CredentialStoreSettings


_MAX_RECORD_BYTES = 128 * 1024


class EncryptedFileCredentialStore:
    """Implement CredentialStore for one Backend process and one private local store."""

    def __init__(self, settings: CredentialStoreSettings) -> None:
        """Remember operator configuration without reading files or creating storage."""
        self._settings = settings
        self._lock = Lock()
        self._available = False

    @property
    def available(self) -> bool:
        """Return the cached configuration hint without I/O or waiting on writes."""
        return self._available

    def refresh_availability(self) -> None:
        """Check key format and directory usability, not decryption of existing records."""
        with self._lock:
            try:
                self._configured()
            except CredentialError:
                self._available = False

    def put(self, key: str, tokens: GithubTokens) -> None:
        """Encrypt before writing, then atomically replace exactly the selected record."""
        reference = _reference(key)
        with self._lock:
            directory, cipher = self._configured()
            temporary = None
            try:
                data = {name: getattr(tokens, name) for name in (
                    "access_token", "refresh_token", "expires_at", "refresh_expires_at")}
                _tokens(data)
                ciphertext = cipher.encrypt(json.dumps(data, separators=(",", ":")).encode("utf-8"))
                if len(ciphertext) > _MAX_RECORD_BYTES:
                    raise CredentialError(error_messages.PROTECTED_CREDENTIAL_VALUE_IS_INVALID)
                with tempfile.NamedTemporaryFile(dir=directory, prefix=".write-", delete=False) as stream:
                    temporary = Path(stream.name)
                    # On Windows the temporary file inherits the operator's private directory ACL.
                    stream.write(ciphertext)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, directory / reference)
                temporary = None
            except (OSError, UnicodeError, ValueError):
                raise CredentialError(error_messages.PROTECTED_CREDENTIAL_WRITE_COULD_NOT_BE_CONFIRMED) from None
            finally:
                if temporary is not None:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        pass  # Do not mask the primary failure; the temporary file holds only ciphertext.

    def get(self, key: str) -> GithubTokens | None:
        """Decrypt the exact record; return None only for a missing entry in a usable store."""
        reference = _reference(key)
        with self._lock:
            directory, cipher = self._configured()
            try:
                record = directory / reference
                if not stat.S_ISREG(record.lstat().st_mode):
                    raise ValueError
                with record.open("rb") as stream:
                    raw = stream.read(_MAX_RECORD_BYTES + 1)
                if len(raw) > _MAX_RECORD_BYTES:
                    raise ValueError
                return _tokens(json.loads(cipher.decrypt(raw).decode("utf-8")))
            except FileNotFoundError:
                self._configured()
                return None
            except (InvalidToken, OSError, ValueError, RecursionError):
                raise CredentialError(error_messages.PROTECTED_CREDENTIAL_READ_FAILED) from None

    def delete(self, key: str) -> None:
        """Remove only the selected UUID file; an absent entry is harmless."""
        reference = _reference(key)
        with self._lock:
            directory, _ = self._configured()
            try:
                (directory / reference).unlink()
            except FileNotFoundError:
                self._configured()
            except OSError:
                raise CredentialError(error_messages.PROTECTED_CREDENTIAL_DELETION_COULD_NOT_BE_CONFIRMED) from None

    def _configured(self) -> tuple[Path, Fernet]:
        """Check operator-owned paths and read one bounded key without caching its bytes."""
        try:
            if not self._settings.directory or not self._settings.key_file:
                raise ValueError
            directory = Path(self._settings.directory).resolve(strict=True)
            key = Path(self._settings.key_file).resolve(strict=True)
            if key.is_relative_to(directory):
                raise ValueError
            directory_stat, key_stat = directory.stat(), key.stat()
            if not stat.S_ISDIR(directory_stat.st_mode) or not stat.S_ISREG(key_stat.st_mode):
                raise ValueError
            if os.name == "posix" and (directory_stat.st_uid != os.geteuid()
                    or key_stat.st_uid != os.geteuid()
                    or (directory_stat.st_mode | key_stat.st_mode) & 0o077):
                raise ValueError
            if not os.access(directory, os.R_OK | os.W_OK | os.X_OK):
                raise ValueError
            with key.open("rb") as stream:
                raw = stream.read(47)
            # Fernet uses 44 encoded bytes. Accept only an optional text-file newline.
            encoded = raw.removesuffix(b"\n").removesuffix(b"\r")
            if len(encoded) != 44 or encoded[-1:] != b"=" or any(
                    byte not in b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_" for byte in encoded[:-1]):
                raise ValueError
            cipher = Fernet(encoded)
        except (OSError, RuntimeError, ValueError):
            self._available = False
            raise CredentialError(error_messages.PROTECTED_CREDENTIAL_CONFIGURATION_IS_UNAVAILABLE) from None
        self._available = True
        return directory, cipher


def _reference(key: str) -> str:
    """Accept canonical UUID strings, never caller-controlled subpaths."""
    try:
        if not isinstance(key, str) or str(UUID(key)) != key:
            raise ValueError
    except ValueError:
        raise CredentialError(error_messages.PROTECTED_CREDENTIAL_REFERENCE_IS_INVALID) from None
    return key


def _tokens(value: object) -> GithubTokens:
    """Validate the stored native value without including it in exceptions."""
    if not isinstance(value, dict) or set(value) != {"access_token", "refresh_token", "expires_at", "refresh_expires_at"}:
        raise CredentialError(error_messages.PROTECTED_CREDENTIAL_VALUE_IS_INVALID)
    if any(not isinstance(value[name], str) or not value[name] for name in ("access_token", "refresh_token")):
        raise CredentialError(error_messages.PROTECTED_CREDENTIAL_VALUE_IS_INVALID)
    for name in ("expires_at", "refresh_expires_at"):
        expiry = value[name]
        try:
            valid = type(expiry) in (int, float) and expiry > 0 and math.isfinite(expiry)
        except OverflowError:
            valid = False
        if not valid:
            raise CredentialError(error_messages.PROTECTED_CREDENTIAL_VALUE_IS_INVALID)
    return GithubTokens(**value)
