"""Compose the opt-in Pass 3 listener pair without provisioning any trust."""

from pathlib import Path

from src.backend.infrastructure.adapters.owner_control import ProtectedOwnerControlFile
from src.backend.infrastructure.adapters.runtime_signatures import fixed_https_origin
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.services.api.owner_api import configure_owner_api
from src.backend.services.api.project_api import create_app
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.api.runtime_listener import ListenerBinding, ListenerPair, owner_server_tls, proxy_server_tls
from src.backend.services.api.runtime_owner_api import RuntimeOwnerHttp


def build_runtime_pair(
    settings: RuntimeSettings, *, origin: str, machine_ca_path: Path, proxy_leaf_path: Path,
) -> ListenerPair:
    """Bind the exact Owner and internal Runtime route surfaces to one database.

    Only the public Machine CA and Caddy leaf are read here. The upstream private
    key is Caddy-owned. Invalid TLS, origin or trust inputs prevent startup.
    """
    if (settings.api_port != 8000 or not machine_ca_path.is_absolute()
            or not proxy_leaf_path.is_absolute() or not Path(settings.owner_control_file).is_absolute()):
        raise ValueError("Invalid paired API configuration")
    origin = fixed_https_origin(origin)
    cert, key = Path(settings.api_cert_file), Path(settings.api_key_file)
    owner_tls = owner_server_tls(cert, key)
    runtime_tls = proxy_server_tls(cert, key, proxy_leaf_path)
    with machine_ca_path.open("rb") as stream:
        machine_ca = stream.read(32 * 1024 + 1)
    control_path = Path(settings.owner_control_file)
    app = create_app(settings=settings)
    db = app.state.database
    try:
        control = ProtectedOwnerControlFile(control_path)
        configure_owner_api(app, control_path)
        RuntimeOwnerHttp(db, control, machine_ca).configure(app)
        runtime = create_runtime_app(db, control, origin)
        return ListenerPair(
            ListenerBinding(app, settings.api_host, 8000, owner_tls),
            ListenerBinding(runtime, settings.api_host, 8001, runtime_tls),
            dispose=db.dispose, log_level=settings.log_level,
        )
    except Exception:
        db.dispose()
        raise
