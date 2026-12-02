"""Keep framing rejection ahead of every Runtime operation, even unsigned ones."""

import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.domain.owner_audit import AuditActor, AuditEventKind, AuditOutcome
from src.backend.services.api.runtime_app import create_runtime_app
from src.backend.services.api.runtime_session_api import RuntimeSessionHttp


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

    def test_proof_audit_is_bounded_unattributed_and_does_not_recurse(self):
        """Failed audit writes must not change denial or consume another audit attempt."""
        from contextlib import nullcontext
        storage, scope = Mock(), Mock()
        storage.open.side_effect = lambda: nullcontext(scope)
        scope.transactions.transaction.side_effect = nullcontext
        scope.owner_audit.append.side_effect = [None, PersistenceError()]
        app = create_runtime_app(storage, Mock(), "https://runtime.fixture.invalid")
        with patch.object(RuntimeSessionHttp, "_observe", side_effect=RuntimeProofError()):
            with TestClient(app, base_url="https://127.0.0.1") as client:
                for _ in range(6):
                    response = client.post(
                        "/runtime/v1/challenges",
                        headers={"Lighthouse-Machine-Certificate": "a" * 64},
                        json={"purpose":"certificate_probe", "machine_certificate_uid": "73f5b24c-e3e4-45a3-a9b5-2566e22e1711"},
                    )
                    self.assertEqual(response.status_code, 401)
        self.assertEqual(scope.owner_audit.append.call_count, 2)
        self.assertEqual(storage.open.call_count, 2)
        for call in scope.owner_audit.append.call_args_list:
            event = call.args[0]
            self.assertEqual(event.kind, AuditEventKind.RUNTIME_PROOF_REJECTED)
            self.assertEqual(event.actor, AuditActor.UNVERIFIED)
            self.assertEqual(event.outcome, AuditOutcome.DENIED)
            self.assertIsNone(event.actor_uid)
            self.assertIsNone(event.machine_certificate_uid)
