"""Own explicit local API startup, separate from the Tauri shell and domain.

Importing this module does not start Uvicorn; only the module entry point calls main.
"""

import argparse
from pathlib import Path

import uvicorn

from src.backend.services.api.project_api import create_app


def main() -> None:
    """Parse an explicit existing-database path and run Uvicorn on IPv4 loopback.

    The port defaults to 8000. Argument errors/help exit through argparse before
    server startup. Runtime startup failures propagate; no database provisioning,
    desktop startup or access logging is installed by this entry point.
    """
    parser = argparse.ArgumentParser(description="Lighthouse local API")
    parser.add_argument("--database", type=Path, required=True, help="Existing SQLite database file")
    parser.add_argument("--port", type=int, default=8000, help="Loopback port (default: 8000)")
    args = parser.parse_args()
    uvicorn.run(create_app(args.database), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
