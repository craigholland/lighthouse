"""Own explicit local API startup, separate from the Tauri shell and domain.

Importing this module does not start Uvicorn; only the module entry point calls main.
"""

import argparse
import os

import uvicorn

from src.backend.services.api.project_api import create_app


def main() -> None:
    """Read explicit PostgreSQL configuration and run one Uvicorn worker on loopback.

    The port defaults to 8000. Argument errors/help exit through argparse before
    server startup. Runtime startup failures propagate; no database provisioning,
    desktop startup or access logging is installed by this entry point.
    """
    parser = argparse.ArgumentParser(description="Lighthouse local API")
    parser.add_argument("--port", type=int, default=8000, help="Loopback port (default: 8000)")
    args = parser.parse_args()
    database_url = os.getenv("LIGHTHOUSE_DATABASE_URL", "")
    if not database_url:
        parser.error("Set LIGHTHOUSE_DATABASE_URL through protected process configuration")
    uvicorn.run(create_app(database_url), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
