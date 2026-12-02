"""Keep framing rejection ahead of every Runtime operation, even unsigned ones."""

import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from src.backend.services.api.runtime_app import create_runtime_app


class RuntimeFramingTests(unittest.TestCase):
    """Malformed transport metadata must not reach repository or storage code."""

    def test_framing_and_ambiguous_singletons_reject_before_request_processing(self):
        """Block transport trailers/encoding and proxy-joined or raw protected duplicates."""
        storage = Mock()
        app = create_runtime_app(storage, Mock(), "https://runtime.fixture.invalid")
        media = [("Content-Type", "application/json"), ("Lighthouse-Machine-Certificate", "a" * 64)]
        for fields in (
            [("Trailer", "Signature")], [("TE", "trailers")], [("Transfer-Encoding", "chunked")],
            [("Content-Encoding", "gzip")], [("Signature", "a"), ("Signature", "b")],
            [("Lighthouse-Runtime", "a,b")], [("Authorization", "token,other")],
        ):
            with self.subTest(field=fields[0][0]), TestClient(app, base_url="https://127.0.0.1") as client:
                response = client.post("/runtime/v1/challenges", headers=media + fields,
                                       content=b'{"purpose":"certificate_probe"}')
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json(), {"code": "invalid_runtime_request"})
        storage.open.assert_not_called()
