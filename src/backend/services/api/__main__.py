"""Explicit local development startup; the desktop shell does not launch Python."""

import argparse
from pathlib import Path

import uvicorn

from .project_api import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Lighthouse read-only Project API")
    parser.add_argument("--database", type=Path, required=True, help="Existing SQLite database file")
    parser.add_argument("--port", type=int, default=8000, help="Loopback port (default: 8000)")
    args = parser.parse_args()
    uvicorn.run(create_app(args.database), host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
