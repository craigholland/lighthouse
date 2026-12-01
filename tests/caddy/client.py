"""Issue real verified TLS requests without redirects or secret-bearing diagnostics."""

import http.client
import json
import os
from pathlib import Path
import socket
import ssl


class Client:
    """Own explicit synthetic certificate files and the selected test endpoint."""

    def __init__(self):
        """Require disposable fixture configuration rather than selecting a live host."""
        self.host = os.environ['LIGHTHOUSE_TEST_CADDY_HOST']
        self.port = int(os.environ.get('LIGHTHOUSE_TEST_CADDY_PORT', '18443'))
        self.server_name = 'lighthouse.test'
        self.certificates = Path(os.environ['LIGHTHOUSE_TEST_CADDY_CERTIFICATES'])
        self.observer = os.environ['LIGHTHOUSE_TEST_CADDY_OBSERVER']

    def context(self, identity='a', *, key=None, authority='server_ca', version=None):
        """Verify server trust/hostname and optionally select one synthetic client."""
        context = ssl.create_default_context(cafile=str(self.certificates / (authority + '.crt')))
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if version:
            context.minimum_version = context.maximum_version = version
        if identity:
            context.load_cert_chain(str(self.certificates / (identity + '.crt')),
                                    str(self.certificates / ((key or identity) + '.key')))
        return context

    def connect(self, context, *, session=None, server_name=None):
        """Connect one bounded TLS socket, preserving verification on every request."""
        raw = socket.create_connection((self.host, self.port), timeout=5)
        try:
            return context.wrap_socket(raw, server_hostname=server_name or self.server_name, session=session)
        except BaseException:
            raw.close()
            raise

    def request(self, target='/health/live', *, identity='a', key=None, method='GET', headers=None, body=b'', context=None, server_name=None):
        """Return one parsed response; keep the raw request target unchanged for tests."""
        context = context or self.context(identity, key=key)
        values = {'Host': self.server_name + ':' + str(self.port), 'Connection': 'close'}
        values.update(headers or {})
        if body:
            values['Content-Length'] = str(len(body))
        request = method + ' ' + target + ' HTTP/1.1\r\n'
        request += ''.join(name + ': ' + value + '\r\n' for name, value in values.items()) + '\r\n'
        with self.connect(context, server_name=server_name) as connection:
            connection.sendall(request.encode('ascii') + body)
            with http.client.HTTPResponse(connection) as response:
                response.begin()
                payload = response.read(65537)
                if len(payload) > 65536:
                    raise ValueError('Test response exceeded bound')
                return response.status, dict(response.getheaders()), payload

    def observe(self, *, clear=False):
        """Read/reset the isolated observer directly, independently of Caddy routes."""
        connection = http.client.HTTPConnection(self.observer, 8000, timeout=5)
        try:
            connection.request('POST' if clear else 'GET', '/__clear' if clear else '/__observations', body=b'')
            with connection.getresponse() as response:
                assert response.status == 200
                return json.loads(response.read(65536))
        finally:
            connection.close()
