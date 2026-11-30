"""Implement the application protected-store port with Windows generic credentials.

Only explicitly namespaced UUID references are accessed. Tokens are never written
to database/plaintext files, enumerated broadly or exposed as API representations.
"""

import ctypes
import json
import sys
from ctypes import wintypes
from hashlib import sha256
from uuid import UUID

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import GithubTokens


class _Credential(ctypes.Structure):
    """Private ctypes layout matching the Windows CREDENTIALW ABI.

    It is an implementation representation, not a domain credential concept.
    Native buffers/pointers are owned by the surrounding read/write operation.
    """

    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


class WindowsCredentialStore:
    """Protect token pairs under the current Windows user's generic credential store.

    Targets combine a stable configured namespace hash and a canonical UUID reference.
    There is no enumeration, unrelated credential reuse, plaintext fallback or
    remote revocation. Non-Windows/native binding failure leaves the capability
    unavailable; successful binding alone does not establish entry access health.
    """

    def __init__(self, database_namespace: str):
        """Set the target namespace and bind native functions without accessing entries.

        Args:
            database_namespace: Stable private deployment namespace, independent of DSN/password.

        Native binding failure is retained as unavailable rather than replaced by file
        storage. Namespace/profile changes can require a new authorization; changing
        a database URL or password does not change an explicitly retained namespace.
        """
        self._prefix = "Lighthouse/GitHub/" + sha256(database_namespace.encode()).hexdigest()[:32] + "/"
        self._api = None
        if sys.platform == "win32":
            try:
                api = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
                api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
                api.CredWriteW.restype = wintypes.BOOL
                api.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(_Credential))]
                api.CredReadW.restype = wintypes.BOOL
                api.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
                api.CredDeleteW.restype = wintypes.BOOL
                api.CredFree.argtypes = [ctypes.c_void_p]
                api.CredFree.restype = None
                self._api = api
            except OSError:
                pass

    @property
    def available(self) -> bool:
        """Whether Windows native API binding succeeded, not whether writes will succeed."""
        return self._api is not None

    def _target(self, key: str) -> str:
        """Validate an opaque canonical UUID and form this adapter's isolated target.

        Raises:
            CredentialError: The reference is invalid or native protection unavailable.
        """
        try:
            if str(UUID(key)) != key or not self.available:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise CredentialError("Protected credential storage is unavailable") from None
        return self._prefix + key

    def put(self, key: str, tokens: GithubTokens) -> None:
        """Write/replace an OS-protected JSON token blob for one validated reference.

        Raises:
            CredentialError: The target, 2560-byte blob limit or native write fails.

        Blob contents include both expiries and token values; they never go to a file
        fallback. Callers independently read back before reporting retained success.
        """
        target = self._target(key)
        raw = json.dumps({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token, "expires_at": tokens.expires_at, "refresh_expires_at": tokens.refresh_expires_at}, separators=(",", ":")).encode()
        if len(raw) > 2560:
            raise CredentialError("Credential exceeds the protected store limit")
        buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        credential = _Credential(Type=1, TargetName=target, CredentialBlobSize=len(raw), CredentialBlob=buffer, Persist=2, UserName="Lighthouse GitHub")
        if not self._api.CredWriteW(ctypes.byref(credential), 0):
            raise CredentialError("Protected credential write failed")

    def get(self, key: str) -> GithubTokens | None:
        """Read a protected pair, returning None for Windows entry-not-found only.

        Raises:
            CredentialError: Target/read failure or an invalid stored blob is encountered.

        Native read buffers are always released with CredFree. Shape/size validation
        is not a provider health check or token refresh.
        """
        target = self._target(key)
        pointer = ctypes.POINTER(_Credential)()
        if not self._api.CredReadW(target, 1, 0, ctypes.byref(pointer)):
            if ctypes.get_last_error() == 1168:
                return None
            raise CredentialError("Protected credential read failed")
        try:
            credential = pointer.contents
            if not 0 < credential.CredentialBlobSize <= 2560:
                raise ValueError
            body = json.loads(ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize))
            if set(body) != {"access_token", "refresh_token", "expires_at", "refresh_expires_at"} or not all(isinstance(body[k], str) and body[k] for k in ("access_token", "refresh_token")) or not all(type(body[k]) in (int, float) and body[k] > 0 for k in ("expires_at", "refresh_expires_at")):
                raise ValueError
            return GithubTokens(**body)
        except (ValueError, TypeError, KeyError, UnicodeError):
            raise CredentialError("Stored protected credential is invalid") from None
        finally:
            self._api.CredFree(pointer)

    def delete(self, key: str) -> None:
        """Delete only the validated target; already-absent entries are harmless.

        Raises:
            CredentialError: Target/native cleanup fails.

        This neither enumerates other credentials nor revokes authorization at GitHub.
        """
        target = self._target(key)
        if not self._api.CredDeleteW(target, 1, 0) and ctypes.get_last_error() != 1168:
            raise CredentialError("Protected credential cleanup failed")
