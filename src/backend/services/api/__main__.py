"""Own explicit local API startup, separate from the Tauri shell and domain.

Importing this module does not start Uvicorn; only the module entry point calls main.
"""

import argparse
from pathlib import Path

import uvicorn

from src.backend.services.api.owner_api import configure_owner_api
from src.backend.services.api.project_api import create_app
from src.backend.infrastructure.configuration import RuntimeSettings


def main() -> None:
    """Resolve explicit settings and run one worker with native loopback by default.

    The port defaults to 8000. Argument errors/help exit through argparse before
    server startup. Runtime startup failures propagate; no database provisioning,
    desktop startup or access logging is installed by this entry point.
    """
    parser = argparse.ArgumentParser(description="Lighthouse local API")
    parser.add_argument("--port", type=int, help="Override the configured API port (default: 8000)")
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), help="Explicit bind override; native default is loopback")
    args = parser.parse_args()
    try:
        settings = RuntimeSettings.from_environment()
        port = settings.api_port if args.port is None else args.port
        if not 1 <= port <= 65535:
            raise ValueError
        tls = (Path(settings.api_cert_file), Path(settings.api_key_file))
        control_path = Path(settings.owner_control_file)
        if not all(path.is_absolute() for path in (*tls, control_path)):
            raise ValueError
        application = create_app(settings=settings)
        configure_owner_api(application, control_path)
    except ValueError:
        parser.error("Lighthouse runtime configuration is missing or invalid")
    uvicorn.run(application, host=args.host or settings.api_host, port=port,
                workers=1, access_log=False, proxy_headers=False, log_level=settings.log_level,
                ssl_certfile=str(tls[0]), ssl_keyfile=str(tls[1]))


if __name__ == "__main__":
    main()
