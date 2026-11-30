"""GitHub transport/translation fixtures; no live network or credentials."""

import io
import json
import unittest
from http.client import IncompleteRead
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs

from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
from src.backend.services.github_contracts import ProviderError


class Response:
    def __init__(self, body, headers=None):
        self.data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.headers = headers or {}
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, size): return self.data[:size]


class Opener:
    def __init__(self, *responses): self.responses, self.requests = list(responses), []
    def open(self, request, timeout):
        self.requests.append((request, timeout))
        response = self.responses.pop(0)
        if isinstance(response, Exception): raise response
        return response


class GithubProviderTests(unittest.TestCase):
    def provider(self, *responses):
        self.opener = Opener(*responses)
        return GithubAuthorization("Iv-fixture", "synthetic-lighthouse", opener=self.opener, now=lambda: 1000)

    def tokens(self, **changes):
        return dict(access_token="fixture-access", refresh_token="fixture-refresh", token_type="bearer", expires_in=28800, refresh_token_expires_in=15897600) | changes

    def test_verified_app_configuration_and_device_grant(self):
        provider = self.provider(Response({"id": 8, "slug": "synthetic-lighthouse", "client_id": "Iv-fixture"}), Response(dict(device_code="fixture-private-device", user_code="ABCD-EFGH", verification_uri="https://github.com/login/device", expires_in=900, interval=5)))
        self.assertEqual(provider.application().id, 8)
        self.assertEqual(provider.begin().interval, 5)
        request, timeout = self.opener.requests[1]
        self.assertEqual(parse_qs(request.data.decode()), {"client_id": ["Iv-fixture"], "scope": ["offline_access"]})
        self.assertLessEqual(timeout, 10)

    def test_mismatched_app_and_non_github_verification_url_rejected(self):
        with self.assertRaises(ProviderError): self.provider(Response({"id": 8, "slug": "other", "client_id": "Iv-other"})).application()
        body = dict(device_code="fixture", user_code="CODE", verification_uri="https://untrusted.example/", expires_in=900, interval=5)
        with self.assertRaises(ProviderError): self.provider(Response(body)).begin()

    def test_expiring_exchange_and_device_refresh_never_send_client_secret(self):
        provider = self.provider(Response(self.tokens()), Response(self.tokens(refresh_token="fixture-rotated")))
        self.assertEqual(provider.exchange("fixture-private-device").expires_at, 29800)
        self.assertEqual(provider.refresh("fixture-refresh").refresh_token, "fixture-rotated")
        for request, _ in self.opener.requests:
            self.assertEqual(request.full_url, "https://github.com/login/oauth/access_token")
            self.assertNotIn("client_secret", parse_qs(request.data.decode()))
            self.assertNotIn("fixture", request.full_url)

    def test_oauth_failures_and_malformed_fields_are_classified(self):
        for body, expected in (({"error": "authorization_pending"}, "pending"), ({"error": "slow_down", "interval": 10}, "slow_down"), ({"error": "expired_token"}, "expired"), ({"error": "access_denied"}, "denied"), ({"error": []}, "invalid_response"), ({"error": {}}, "invalid_response"), (self.tokens(token_type=None), "invalid_response"), (self.tokens(token_type=123), "invalid_response"), (self.tokens(refresh_token=None), "invalid_response"), (self.tokens(expires_in=True), "invalid_response")):
            with self.subTest(body=body), self.assertRaises(ProviderError) as error:
                self.provider(Response(body)).exchange("fixture-device")
            self.assertEqual(error.exception.kind, expected)

    def test_network_incomplete_response_rate_limits_and_revocation(self):
        for exception, kind in ((URLError("fixture"), "unavailable"), (IncompleteRead(b"partial"), "unavailable"), (HTTPError("https://api.github.com/user", 401, "fixture", {}, io.BytesIO()), "revoked"), (HTTPError("https://api.github.com/user", 429, "fixture", {"Retry-After": "30"}, io.BytesIO()), "rate_limited")):
            with self.subTest(kind=kind), self.assertRaises(ProviderError) as error:
                self.provider(exception).user("fixture-token")
            self.assertEqual(error.exception.kind, kind)

    def test_oversized_invalid_json_and_types_are_rejected(self):
        for raw in (b"x" * 1_048_577, b"not json", b"[]", b'{"id":true,"login":"fixture"}'):
            with self.subTest(raw=raw[:50]), self.assertRaises(ProviderError):
                self.provider(Response(raw)).user("fixture")

    def test_retry_after_blocks_subsequent_requests_instead_of_hammering_provider(self):
        now = [1000.0]
        opener = Opener(HTTPError("https://api.github.com/user", 429, "fixture", {"Retry-After": "30"}, io.BytesIO()), Response({"id": 10, "login": "fixture"}))
        provider = GithubAuthorization("Iv-fixture", "synthetic-lighthouse", opener=opener, now=lambda: now[0], monotonic=lambda: now[0])
        with self.assertRaises(ProviderError): provider.user("fixture")
        with self.assertRaises(ProviderError): provider.user("fixture")
        self.assertEqual(len(opener.requests), 1)
        now[0] += 30
        self.assertEqual(provider.user("fixture").id, 10)

    def test_installation_pagination_and_filtering(self):
        def installation(index, **changes):
            return dict(id=index, app_id=8, suspended_at=None, account={"id": index + 1000, "login": f"synthetic-{index}", "type": "User" if index % 2 else "Organization"}) | changes
        first = [installation(index) for index in range(1, 101)]
        first[0]["app_id"] = 999
        first[1]["suspended_at"] = "fixture-suspended"
        provider = self.provider(Response({"total_count": 101, "installations": first}, {"Link": '<https://api.github.com/user/installations?per_page=100&page=2>; rel="next"'}), Response({"total_count": 101, "installations": [installation(101)]}))
        owners = provider.owners("fixture-token", 8)
        self.assertEqual(len(owners), 99)
        self.assertEqual(owners[-1].github_id, 1101)
        self.assertEqual({row.account_type for row in owners}, {"user", "organization"})
        self.assertEqual(len(self.opener.requests), 2)
        self.assertEqual(self.opener.requests[0][0].get_header("Authorization"), "Bearer fixture-token")

    def test_missing_pagination_and_hostile_links_fail_instead_of_truncating_or_leaking_token(self):
        for headers in ({}, {"Link": '<https://untrusted.example/page=2>; rel="next"'}, {"Link": '<https://api.github.com/other?page=2>; rel="next"'}):
            with self.subTest(headers=headers), self.assertRaises(ProviderError):
                provider = self.provider(Response({"total_count": 101, "installations": []}, headers))
                provider.owners("fixture-token", 8)
            self.assertEqual(len(self.opener.requests), 1)


if __name__ == "__main__": unittest.main()
