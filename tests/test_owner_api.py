"""Check the packaged native API transport boundary without live credentials."""

import base64
from pathlib import Path
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.backend.domain.errors.owner_security import OwnerAuthorizationError
from src.backend.services.api.owner_api import configure_owner_api


class OwnerApiTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.writes = []
        calls = self.calls

        class FixtureOwner:
            def invoke_operator(self, action, proof, arguments):
                calls.append((action, proof, tuple(arguments)))
                if proof != bytes(range(32)):
                    raise OwnerAuthorizationError()
                return {"status": "fixture"}

            def public_status(self):
                return "recovery_required"

            def invoke(self, action, bearer, arguments):
                calls.append((action, bearer, tuple(arguments)))
                if action != "begin" and bearer != "synthetic-native":
                    raise OwnerAuthorizationError()
                return {"status": "fixture"}

        app = FastAPI()

        @app.get("/health/live")
        def live():
            return {"status": "alive"}

        @app.get("/api/projects")
        def projects():
            return [{"name": "fixture"}]

        @app.post("/api/projects")
        def save():
            self.writes.append(True)
            return {"status": "not-ready"}

        configure_owner_api(app, Path.cwd() / "synthetic", owner_api=FixtureOwner())
        self.client = TestClient(app, base_url="https://127.0.0.1")
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer synthetic-native", "Origin": "https://tauri.localhost"}

    def test_untrusted_browser_or_plaintext_never_reaches_auth(self):
        for headers in (
            {"Origin": "http://127.0.0.1:1420"},
            {"Origin": "https://elsewhere.invalid", "Authorization": "Bearer synthetic-native"},
        ):
            self.assertEqual(self.client.get("/api/projects", headers=headers).status_code, 403)
        with TestClient(self.client.app, base_url="http://127.0.0.1") as plaintext:
            self.assertEqual(plaintext.get("/api/projects", headers=self.headers).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_metadata_requires_owner_and_does_not_enable_unfenced_write(self):
        self.assertEqual(self.client.get("/api/projects").status_code, 401)
        response = self.client.get("/api/projects", headers=self.headers)
        self.assertEqual(response.json(), [{"name": "fixture"}])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.post("/api/projects", headers=self.headers).status_code, 503)
        self.assertEqual(self.writes, [])

    def test_health_is_public_without_yielding_administration(self):
        self.assertEqual(self.client.get("/health/live").status_code, 200)
        self.assertEqual(self.client.get("/health/live?extra=1").status_code, 401)
        self.assertEqual(self.calls, [])

    def test_public_recovery_status_has_no_identity_or_mutation_surface(self):
        path = "/api/owner/recovery/status"
        response = self.client.get(path)
        self.assertEqual(response.json(), {"status": "recovery_required"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get(path + "?details=true").status_code, 404)
        self.assertEqual(self.client.post(path, json={}).status_code, 404)
        self.assertEqual(self.client.get(path, headers={"Origin": "https://elsewhere.invalid"}).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_private_operator_transport_never_accepts_owner_bearer_or_webview(self):
        prefix = "/api/owner/operator"
        capability = base64.urlsafe_b64encode(bytes(range(32))).decode().rstrip("=")
        headers = {"Authorization": "Lighthouse-Operator " + capability}
        body = {"operation_uid": "11111111-2222-4333-8444-555555555555"}
        for route in (prefix + "/receipt?detail=1", prefix + "/unlisted", prefix + "/%72eceipt"):
            self.assertEqual(self.client.post(route, json=body, headers=headers).status_code, 404)
        self.assertEqual(self.client.get(prefix + "/receipt", headers=headers).status_code, 404)
        self.assertEqual(self.client.post(prefix + "/receipt", json=body, headers=self.headers).status_code, 403)
        self.assertEqual(self.client.post(prefix + "/receipt", json=body,
                                         headers={"Authorization": "Bearer synthetic-native"}).status_code, 401)
        self.assertEqual(self.client.post(prefix + "/receipt", json=body,
                                         headers=headers | {"Origin": "https://tauri.localhost"}).status_code, 403)
        self.assertEqual(self.client.post(prefix + "/receipt", json=body | {"paper_code": "synthetic"},
                                         headers=headers).status_code, 401)
        self.assertEqual(self.calls, [])
        response = self.client.post(prefix + "/receipt", json=body, headers=headers)
        self.assertEqual(response.json(), {"status": "fixture"})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.calls, [("receipt", bytes(range(32)), ("operation_uid",))])
        self.assertEqual(self.client.get("/api/projects", headers=headers).status_code, 401)
        with TestClient(self.client.app, base_url="http://127.0.0.1") as plaintext:
            self.assertEqual(plaintext.post(prefix + "/receipt", json=body, headers=headers).status_code, 403)

    def test_validate_host_and_duplicate_authorization_before_backend(self):
        self.assertEqual(self.client.get("/api/projects", headers=self.headers | {
            "Host": "example.invalid",
        }).status_code, 400)
        duplicate = [("Authorization", "Bearer synthetic-native"), ("Authorization", "Bearer other")]
        self.assertEqual(self.client.get("/api/projects", headers=duplicate).status_code, 401)
        self.assertEqual(self.calls, [])

    def test_exact_login_route_is_bounded_and_duplicate_fields_are_rejected(self):
        base = {"Origin": "https://tauri.localhost", "Content-Type": "application/json"}
        self.assertEqual(self.client.post("/api/owner/session/begin", json={}, headers=base).status_code, 200)
        self.calls.clear()
        for body in (b'a' * 32769, b'{"x":0,"x":1}'):
            response = self.client.post("/api/owner/session/begin", content=body, headers=base)
            self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.post("/api/owner/unlisted", json={}, headers=base).status_code, 401)
        self.assertEqual(self.calls, [])
