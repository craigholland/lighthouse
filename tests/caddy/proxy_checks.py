"""Run the separate actual-Caddy TLS/admission suite with private disposable PKI."""

import http.client
import ssl
import unittest

from tests.caddy.client import Client


class ProxyChecks(unittest.TestCase):
    """Prove transport rejection and zero upstream observations for disallowed traffic."""

    @classmethod
    def setUpClass(cls):
        """Reject unreadable fixtures before interpreting failures as TLS evidence."""
        client = Client()
        for identity in ('a', 'b', 'untrusted', 'selfsigned', 'expired', 'wrongusage', 'unlisted', 'samekey'):
            client.context(identity, key='a' if identity == 'samekey' else None)
        status, _, _ = client.request()
        if status != 200:
            raise RuntimeError('The positive mTLS/upstream control must succeed first')

    def setUp(self):
        self.client = Client()
        self.client.observe(clear=True)

    def test_valid_individual_clients_and_health_routes(self):
        for identity in ('a', 'b'):
            for path in ('/health/live', '/health/ready'):
                status, headers, _ = self.client.request(path, identity=identity)
                self.assertEqual(status, 200)
                self.assertEqual(headers.get('Cache-Control'), 'no-store')
        self.assertEqual(len(self.client.observe()), 4)

    def test_tls12_and_tls13_are_verified(self):
        for version in (ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3):
            status, _, _ = self.client.request(context=self.client.context(version=version))
            self.assertEqual(status, 200)

    def test_missing_certificate_never_reaches_upstream(self):
        context = self.client.context(identity=None)
        with self.assertRaises((ssl.SSLError, ConnectionResetError)):
            self.client.request(context=context)
        self.assertEqual(self.client.observe(), [])

    def test_chain_expiry_usage_and_leaf_allowlist_are_independent_checks(self):
        # Bad chain/time/usage leaves ARE deliberately loaded in the test allowlist.
        for identity in ('untrusted', 'selfsigned', 'expired', 'wrongusage', 'unlisted', 'samekey'):
            context = self.client.context(identity, key='a' if identity == 'samekey' else None)
            with self.subTest(identity=identity), self.assertRaises((ssl.SSLError, ConnectionResetError)):
                self.client.request(context=context)
        self.assertEqual(self.client.observe(), [])

    def test_server_ca_and_hostname_verification_are_required(self):
        with self.assertRaises(ssl.SSLError):
            self.client.request(context=self.client.context(authority='untrusted_ca'))
        with self.assertRaises(ssl.SSLError):
            self.client.request(server_name='wrong-host.test')
        self.assertEqual(self.client.observe(), [])

    def test_http_host_must_match_the_verified_tls_host(self):
        status, _, _ = self.client.request(headers={'Host': 'other.test'})
        self.assertEqual(status, 421)
        self.assertEqual(self.client.observe(), [])

    def test_only_two_canonical_bare_get_targets_reach_upstream(self):
        paths = ('/health/credentials', '/api/projects', '/api/repo-accounts',
                 '/api/github/configuration', '/api/github/authorizations',
                 '/api/repo-accounts/absent/repositories', '/health', '/health/live/',
                 '/HEALTH/LIVE', '/health/LIVE', '/health/%6cive', '/health%2flive',
                 '/health%252flive', '//health/live', '/health//live', '/health/./live',
                 '/unknown/../health/live', '/health/live/../../api/projects',
                 '/health\\live', '/health/live?sensitive-query-canary=1',
                 '/denied-path-sensitive-canary', 'https://lighthouse.test/health/live')
        for path in paths:
            with self.subTest(target=path):
                status, _, _ = self.client.request(path)
                self.assertIn(status, (400, 404, 405, 421))
        for method in ('POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS', 'HEAD', 'CONNECT', 'TRACE'):
            with self.subTest(method=method):
                status, _, _ = self.client.request(method=method)
                self.assertIn(status, (400, 404, 405, 421))
        self.assertEqual(self.client.observe(), [])

    def test_client_identity_forwarding_browser_and_sensitive_headers_are_removed(self):
        headers = {'Forwarded': 'for=forwarded-canary;proto=https', 'X-Forwarded-For': '198.51.100.99',
                   'X-Forwarded-Proto': 'spoofed-proto', 'X-Forwarded-Host': 'spoofed-host',
                   'Authorization': 'Bearer authorization-sensitive-canary', 'Cookie': 'secret=cookie-sensitive-canary',
                   'X-Client-Cert': 'identity-sensitive-canary', 'Client-Cert': 'certificate-sensitive-canary',
                   'X-Lighthouse-CSRF': 'csrf-sensitive-canary', 'Origin': 'https://untrusted.test',
                   'X-Test-Secret': 'custom-header-sensitive-canary'}
        status, _, _ = self.client.request(headers=headers, body=b'body-sensitive-canary')
        self.assertEqual(status, 200)
        rows = self.client.observe()
        self.assertEqual(len(rows), 1)
        retained = {name.lower(): value for name, value in rows[0]['headers'].items()}
        self.assertEqual(retained['host'], '127.0.0.1')
        for name in headers:
            self.assertNotIn(name.lower(), retained)


if __name__ == '__main__':
    unittest.main()
