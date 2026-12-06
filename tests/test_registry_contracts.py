"""Check the small registry/Node contract increment without live infrastructure."""

import unittest
from contextlib import contextmanager
from uuid import UUID
from unittest.mock import Mock

from src.backend.domain.agent import Agent
from src.backend.domain.errors.registry import LocalInstallationAssociationError
from src.backend.domain.node_status import NodeAvailability
from src.backend.domain.registry import AgentRuntime, LocalInstallation, Machine, Node
from src.backend.services.lighthouse_node.availability_service import NodeAvailabilityService
from src.backend.services.models.registry import AgentRegistration, LocalInstallationCreate, RuntimeRegistration
from src.backend.services.registry_service import RegistryService


class RegistryContractTests(unittest.TestCase):
    def test_owner_registers_native_identities_with_audit_in_each_write_scope(self):
        from src.backend.domain.administration import OwnerAuthority

        state = {"installation": None, "agents": [], "runtimes": [], "depth": 0}
        repository = Mock()
        repository.get_installation.side_effect = lambda: state["installation"]
        repository.add_installation.side_effect = lambda value: state.update(installation=value)
        repository.list_agents.side_effect = lambda: tuple(state["agents"])
        repository.add_agent.side_effect = state["agents"].append
        repository.get_agent.side_effect = lambda uid: next((a for a in state["agents"] if a.uid == uid), None)
        repository.list_runtimes.side_effect = lambda: tuple(state["runtimes"])
        repository.add_runtime.side_effect = state["runtimes"].append

        class Transactions:
            @contextmanager
            def transaction(inner, *, read_only=False):
                self.assertFalse(read_only)
                state["depth"] += 1
                try:
                    yield
                finally:
                    state["depth"] -= 1

        audit = Mock()
        audit.append.side_effect = lambda record: self.assertEqual(state["depth"], 1)
        service = RegistryService(repository, Transactions(), audit)
        owner = OwnerAuthority()
        first = service.initialize_local_installation(LocalInstallationCreate(machine_name="KEVEN"), owner=owner)
        agent = service.register_agent(AgentRegistration(name="Codex"), owner=owner).agents[0]
        runtime = service.register_runtime(RuntimeRegistration(agent_uid=agent.uid, name="Codex A", integration_key="codex"), owner=owner).runtimes[0]
        self.assertEqual(runtime.node_uid, first.installation.node.uid)
        self.assertIsNone(runtime.credential_ref)
        self.assertEqual(audit.append.call_count, 3)
        self.assertEqual(state["depth"], 0)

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

        result = RegistryService(Repository(), Transactions(), Mock()).snapshot()
        self.assertEqual(result.installation.node.machine_uid, installation.machine.uid)
        self.assertEqual({runtime.agent_uid for runtime in result.runtimes}, {agent.uid})
        self.assertEqual(len({runtime.uid for runtime in result.runtimes}), 2)
        self.assertTrue(all(runtime.credential_ref is None for runtime in result.runtimes))

    def test_reconstitution_rejects_a_different_host_association(self):
        with self.assertRaises(LocalInstallationAssociationError):
            LocalInstallation(Machine(UUID(int=1), "Host"), Node(UUID(int=2), UUID(int=3)))

    def test_registration_cannot_report_success_when_audit_fails(self):
        from src.backend.domain.administration import OwnerAuthority

        class Transactions:
            @contextmanager
            def transaction(self, *, read_only=False):
                yield

        audit = Mock()
        audit.append.side_effect = RuntimeError("audit failed")
        service = RegistryService(Mock(), Transactions(), audit)
        with self.assertRaisesRegex(RuntimeError, "audit failed"):
            service.register_agent(AgentRegistration(name="Codex"), owner=OwnerAuthority())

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
