"""Only Lighthouse's namespaced generic credentials in Windows Credential Manager."""

import ctypes
import json
import sys
from ctypes import wintypes
from hashlib import sha256
from uuid import UUID

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import GithubTokens


class _Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


class WindowsCredentialStore:
    def __init__(self, database_namespace: str):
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
        return self._api is not None

    def _target(self, key: str) -> str:
        try:
            if str(UUID(key)) != key or not self.available:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise CredentialError("Protected credential storage is unavailable") from None
        return self._prefix + key

    def put(self, key: str, tokens: GithubTokens) -> None:
        target = self._target(key)
        raw = json.dumps({"access_token": tokens.access_token, "refresh_token": tokens.refresh_token, "expires_at": tokens.expires_at, "refresh_expires_at": tokens.refresh_expires_at}, separators=(",", ":")).encode()
        if len(raw) > 2560:
            raise CredentialError("Credential exceeds the protected store limit")
        buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        credential = _Credential(Type=1, TargetName=target, CredentialBlobSize=len(raw), CredentialBlob=buffer, Persist=2, UserName="Lighthouse GitHub")
        if not self._api.CredWriteW(ctypes.byref(credential), 0):
            raise CredentialError("Protected credential write failed")

    def get(self, key: str) -> GithubTokens | None:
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
        target = self._target(key)
        if not self._api.CredDeleteW(target, 1, 0) and ctypes.get_last_error() != 1168:
            raise CredentialError("Protected credential cleanup failed")
