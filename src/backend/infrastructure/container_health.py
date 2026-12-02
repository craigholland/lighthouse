"""Probe backend readiness over verified HTTPS using only the pinned CA."""

from http.client import HTTPSConnection
import os
import ssl
import sys


def main() -> None:
    """Exit only on exact HTTPS readiness; never retry with weaker trust."""
    ready = False
    try:
        port = int(os.environ.get("LIGHTHOUSE_API_PORT", "8000"))
        if not 1 <= port <= 65535:
            raise ValueError
        trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        trust.load_verify_locations(cafile=os.environ["LIGHTHOUSE_API_CA_FILE"])
        connection = HTTPSConnection("127.0.0.1", port, timeout=3, context=trust)
        try:
            connection.request("GET", "/health/ready")
            ready = connection.getresponse().status == 200
        finally:
            connection.close()
    except Exception:
        pass
    sys.exit(0 if ready else 1)


if __name__ == "__main__":
    main()
