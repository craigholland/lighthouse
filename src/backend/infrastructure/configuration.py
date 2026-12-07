"""Resolve explicit native/container settings at the outer composition boundary.

Database and credential bootstrap files are operator-owned configuration. GitHub token
pairs are retained only by the separately injected protected CredentialStore.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
import os
from pathlib import Path

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


@dataclass(frozen=True, slots=True)
class CredentialStoreSettings:
    """Locate the Owner-provisioned encrypted store without reading secret material.

    Attributes:
        directory: Private persistent directory for encrypted GitHub token records.
        key_file: Protected installation-key file outside the token directory.

    These infrastructure settings select no alternate provider. The MVP storage
    adapter and RuntimeSettings wiring consume them after the contract handoff;
    construction performs no I/O, creates no directory and generates no key.
    """

    directory: str = field(default="", repr=False)
    key_file: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class OpenBaoSettings:
    """Retain staged prior composition until the local-store B handoff replaces it.

    This is not an alternate MVP provider selection. No identity material is read
    by construction; B removes this value with its retired OpenBao wiring.
    """

    address: str = ""
    ca_certificate_file: str = field(default="", repr=False)
    role_id_file: str = field(default="", repr=False)
    secret_id_file: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class RuntimeSettings:
    """Private database target and public process settings, with safe representations.

    Database URLs are excluded from repr. Construction performs no database,
    provider or protected-store operations; explicit resolution may read one
    mounted database password file. Native loopback remains the default.
    """

    database_url: URL = field(repr=False)
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    github_client_id: str = ""
    github_app_slug: str = ""
    environment_name: str = "local"
    log_level: str = "info"
    openbao: OpenBaoSettings = field(default_factory=OpenBaoSettings, repr=False)

    @classmethod
    def from_environment(cls, *, database_url: str | URL | None = None,
                         environment: Mapping[str, str] | None = None) -> "RuntimeSettings":
        """Resolve one unambiguous database source and bounded process options.

        Args:
            database_url: Explicit caller-owned target, overriding environment DB settings.
            environment: Supplied configuration mapping; process environment by default.

        Raises:
            ValueError: Missing, ambiguous or invalid configuration, without secret/path detail.

        A native URL or a structured target plus mounted password file is supported.
        No provider tokens, plaintext credential fallback or database discovery exists.
        """
        source = os.environ if environment is None else environment
        try:
            url = _database_url(database_url, source)
            host = source.get("LIGHTHOUSE_API_HOST", "127.0.0.1")
            port = int(source.get("LIGHTHOUSE_API_PORT", "8000"))
            level = source.get("LIGHTHOUSE_LOG_LEVEL", "info")
            name = source.get("LIGHTHOUSE_ENVIRONMENT", "local")
            if (host not in ("127.0.0.1", "0.0.0.0") or not 1 <= port <= 65535
                    or level not in ("critical", "error", "warning", "info", "debug")
                    or name not in ("local", "development", "deployment", "test")):
                raise ValueError
            return cls(database_url=url, api_host=host, api_port=port,
                       github_client_id=source.get("LIGHTHOUSE_GITHUB_APP_CLIENT_ID", ""),
                       github_app_slug=source.get("LIGHTHOUSE_GITHUB_APP_SLUG", ""),
                       environment_name=name, log_level=level,
                       openbao=OpenBaoSettings(source.get("LIGHTHOUSE_OPENBAO_ADDRESS", ""),
                           source.get("LIGHTHOUSE_OPENBAO_CA_FILE", ""),
                           source.get("LIGHTHOUSE_OPENBAO_ROLE_ID_FILE", ""),
                           source.get("LIGHTHOUSE_OPENBAO_SECRET_ID_FILE", "")))
        except (ValueError, TypeError, OSError, UnicodeError, ArgumentError):
            raise ValueError("Lighthouse runtime configuration is missing or invalid") from None


def _database_url(override: str | URL | None, source: Mapping[str, str]) -> URL:
    """Build a Psycopg URL without concatenation, logging or credential defaults."""
    if override is not None:
        url = make_url(override)
    elif source.get("LIGHTHOUSE_DATABASE_URL"):
        if any(source.get("LIGHTHOUSE_DATABASE_" + name) for name in ("HOST", "PORT", "USER", "PASSWORD_FILE")):
            raise ValueError("Ambiguous database source")
        url = make_url(source["LIGHTHOUSE_DATABASE_URL"])
    else:
        password_file = Path(source.get("LIGHTHOUSE_DATABASE_PASSWORD_FILE", ""))
        # Bound private-file reads; reject empty/NUL/multiline passwords safely.
        with password_file.open("rb") as stream:
            raw = stream.read(4099)
        if len(raw) > 4098:
            raise ValueError("Database password file exceeds its bound")
        password = raw.decode("utf-8").rstrip("\r\n")
        if not password or len(password.encode()) > 4096 or any(c in password for c in "\x00\r\n"):
            raise ValueError("Invalid database password file")
        host, user = source.get("LIGHTHOUSE_DATABASE_HOST"), source.get("LIGHTHOUSE_DATABASE_USER")
        if not host or not user:
            raise ValueError("Missing database target")
        port = int(source.get("LIGHTHOUSE_DATABASE_PORT", "5432"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid database port")
        url = URL.create("postgresql+psycopg", username=user, password=password,
                         host=host, port=port, database="lighthousedb")
    if url.drivername != "postgresql+psycopg" or not url.database:
        raise ValueError("Unsupported database target")
    return url
