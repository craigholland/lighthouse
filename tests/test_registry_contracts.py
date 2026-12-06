"""Check the small registry/Node contract increment without live infrastructure."""

import unittest
from contextlib import contextmanager
from uuid import UUID

from src.backend.domain.agent import Agent
from src.backend.domain.errors.registry import LocalInstallationAssociationError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import AgentRuntime, LocalInstallation, Machine, Node
from src.backend.services.lighthouse_node.availability_service import NodeAvailabilityService
from src.backend.services.models.registry import AgentRegistration
from src.backend.services.registry_service import RegistryService


class RegistryContractTests(unittest.TestCase):
    def test_two_contexts_share_an_agent_but_keep_runtime_identity(self):
        agent = Agent(UUID(int=1), "Codex")
        node = Node(UUID(int=3), UUID(int=2))
        runtimes = tuple(
            AgentRuntime(UUID(int=n), agent.uid, node.uid, name, "codex")
            for n, name in ((4, "Codex Runtime A"), (5, "Codex Runtime B"))
        )
        installation = LocalInstallation(Machine(node.machine_uid, "Owner host"), node)

        class Repository:
            def get_installation(self):
                return installation

            def list_agents(self):
                return (agent,)

            def list_runtimes(self):
                return runtimes

        class Transactions:
            @contextmanager
            def transaction(inner, *, read_only=False):
                self.assertTrue(read_only)
                yield

        result = RegistryService(Repository(), Transactions()).snapshot()
        self.assertEqual(result.installation.node.machine_uid, installation.machine.uid)
        self.assertEqual({runtime.agent_uid for runtime in result.runtimes}, {agent.uid})
        self.assertEqual(len({runtime.uid for runtime in result.runtimes}), 2)
        self.assertTrue(all(runtime.credential_ref is None for runtime in result.runtimes))

    def test_reconstitution_rejects_a_different_host_association(self):
        with self.assertRaises(LocalInstallationAssociationError):
            LocalInstallation(Machine(UUID(int=1), "Host"), Node(UUID(int=2), UUID(int=3)))

    def test_temporary_mutation_cannot_report_success(self):
        service = RegistryService(None, None)
        with self.assertRaisesRegex(NotImplementedError, "MVP-02"):
            service.register_agent(AgentRegistration(name="Codex"))

    def test_status_preview_never_claims_readiness(self):
        node = Node(UUID(int=2), UUID(int=1))
        for mode in NodeAvailability:
            status = NodeAvailabilityService(node, mode).get_status()
            self.assertIs(status.desired_mode, mode)
            self.assertFalse(status.ready or status.postgres_ready or status.redis_ready)
            self.assertIn("preview", status.detail)
        self.assertIs(NodeAvailabilityService(node).get_status().desired_mode, NodeAvailability.ENABLED)


if __name__ == "__main__":
    unittest.main()
