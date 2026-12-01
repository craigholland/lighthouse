"""Test-only upstream that records admission; never part of a deployment image."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

observations = []
lock = threading.Lock()


class Observer(BaseHTTPRequestHandler):
    """Expose a private test-control surface and two Host-validated health routes."""

    def log_message(self, *args):
        """Suppress raw HTTP logging; assertions use private in-memory observations."""

    def do_GET(self):
        """Record actual forwarded requests and return only synthetic health data."""
        if self.path == '/__observations':
            with lock:
                result = list(observations)
            return self.reply(200, result)
        with lock:
            observations.append({'method': self.command, 'path': self.path, 'headers': dict(self.headers)})
        if self.headers.get('Host') != '127.0.0.1':
            return self.reply(400, {'detail': 'Invalid host'})
        if self.path not in ('/health/live', '/health/ready'):
            return self.reply(404, {'detail': 'Unknown route'})
        return self.reply(200, {'status': 'alive' if self.path.endswith('live') else 'ready'})

    def do_POST(self):
        """Clear only test observations, never provide a production control endpoint."""
        if self.path == '/__clear':
            with lock:
                observations.clear()
            return self.reply(200, {})
        with lock:
            observations.append({'method': self.command, 'path': self.path, 'headers': dict(self.headers)})
        return self.reply(405, {})

    def reply(self, status, value):
        """Write bounded synthetic JSON and close the request connection."""
        payload = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(payload)


if __name__ == '__main__':
    ThreadingHTTPServer(('0.0.0.0', 8000), Observer).serve_forever()
