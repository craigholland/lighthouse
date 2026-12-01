"""Probe local backend readiness with a bounded standard-library HTTP request."""

import os
import sys
from urllib.request import urlopen


def main() -> None:
    """Exit successfully only on HTTP readiness, without printing internal errors."""
    try:
        port = int(os.environ.get("LIGHTHOUSE_API_PORT", "8000"))
        if not 1 <= port <= 65535:
            raise ValueError
        with urlopen(f"http://127.0.0.1:{port}/health/ready", timeout=3) as response:
            ready = response.status == 200
    except Exception:
        ready = False
    sys.exit(0 if ready else 1)


if __name__ == "__main__":
    main()
