"""Check concrete signature, restricted proof and official SDK boundaries."""

from datetime import UTC, datetime
from uuid import uuid4
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from sqlalchemy import update

from src.backend.domain.agent import Agent
from src.backend.domain.errors.registry import NodeUnavailableError
from src.backend.domain.registry import AgentRuntime, LocalInstallation, Machine, Node
from src.backend.domain.runtime_credential import RuntimeCredential, RuntimePossession
from src.backend.infrastructure.adapters.runtime_signatures import Ed25519RuntimeSignatureVerifier
from src.backend.infrastructure.database.models.registry_records import NodeRecord
from tests.postgres_fixtures import PostgresTestCase


class SignatureTests(unittest.TestCase):
    """Use the actual crypto library, not a synthetic verifier."""

    def test_exact_bytes_and_unusable_public_authority(self):
        private = Ed25519PrivateKey.generate()
        public = private.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
        challenge = b"synthetic bound challenge"
        signature = private.sign(challenge)
        verify = Ed25519RuntimeSignatureVerifier().verify
        self.assertTrue(verify(public, challenge, signature))
        self.assertFalse(verify(public, challenge + b"other", signature))
        with self.assertRaises(NodeUnavailableError):
            verify(b"not public DER", challenge, signature)


class NodeRepositoryTests(PostgresTestCase):
    """Check current-pair evidence under the real PostgreSQL adapter."""

    def test_proof_requires_current_enabled_authority_and_suspend_preserves_evidence(self):
        machine, node, agent, runtime, credential = (uuid4() for _ in range(5))
        now = datetime.now(UTC)
        registry, repository = self.resources.registry, self.resources.node
        transactions = self.resources.transactions
        with transactions.transaction():
            registry.add_installation(LocalInstallation(Machine(machine, "Synthetic"), Node(node, machine)))
            registry.add_agent(Agent(agent, "Synthetic"))
            registry.add_runtime(AgentRuntime(runtime, agent, node, "Synthetic", "test"))
            registry.add_credential(RuntimeCredential(credential, runtime, b"public fixture", now))
            self.assertFalse(repository.record_possession(RuntimePossession(runtime, credential, now)))
            registry.save_runtime(AgentRuntime(runtime, agent, node, "Synthetic", "test", credential_ref=credential))
            self.assertTrue(repository.record_possession(RuntimePossession(runtime, credential, now)))
        with self.connection() as connection:
            connection.execute(update(NodeRecord).values(desired_mode="SUSPENDED"))
        with transactions.transaction():
            self.assertFalse(repository.record_possession(RuntimePossession(runtime, credential, datetime.now(UTC))))
            self.assertEqual(repository.get_possession(runtime, credential).established_datetime, now)


class McpBoundaryTests(unittest.TestCase):
    """Run the official SDK middleware without opening a network listener."""

    def test_missing_token_and_failed_authority_are_distinct(self):
        from src.backend.services.lighthouse_node.http_api import make_http_app

        class UnavailableWorkers:
            """Raise the real dependency error when the SDK checks a bearer."""

            def runtime_call(self, _operation):
                """Represent unavailable authority without admitting the token."""
                raise NodeUnavailableError("synthetic dependency failure")

        with TestClient(make_http_app(UnavailableWorkers()), base_url="https://localhost") as client:
            self.assertEqual(client.post("/mcp", content=b"{}").status_code, 401)
            rejected = client.post("/mcp", content=b"{}", headers={"Authorization": "Bearer synthetic"})
            self.assertEqual(rejected.status_code, 503)
            self.assertEqual(rejected.json(), {"detail": "Node authority is unavailable"})
