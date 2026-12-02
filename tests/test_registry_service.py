"""Test Registry's validated application contract separately from HTTP."""

import unittest
from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import UUID

from pydantic import ValidationError

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.errors.registry import RegistryNotFoundError
from src.backend.domain.machine import Machine
from src.backend.domain.registry_lifecycle import LifecycleAction, RegistryStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation
from src.backend.services.contracts.owner_audit_repository import OwnerAuditStore
from src.backend.services.contracts.registry_repository import RegistryRepository
from src.backend.services.models.registry import (
    AgentView, AssociateMachine, AssociationView, CloseAssociation, LifecycleChange,
    MachineAssociationView, MachineView, RegisterIdentity, RegisterMachine, RegisterRuntime,
    RegistryRead, RegistryTarget, RuntimeView,
)
from src.backend.services.registry_service import RegistryService


class RegistryServiceTests(unittest.TestCase):
    def setUp(self):
        self.events = Mock()
        self.repo = Mock(spec=RegistryRepository)
        self.audit = Mock(spec=OwnerAuditStore)
        self.fence = Mock(digest=b"fixture")
        self.events.attach_mock(self.repo, "repo")
        self.events.attach_mock(self.fence, "fence")
        self.service = RegistryService(self.repo, self.audit, self)
        self.now = datetime(2026, 12, 2, tzinfo=UTC)
        self.agent = Agent(UUID(int=31), "Agent")
        self.runtime = AgentRuntime(UUID(int=32), self.agent.uid, "Runtime")
        self.machine = Machine(UUID(int=33), "Machine", self.now)
        self.interval = RuntimeMachineAssociation(UUID(int=34), self.runtime.uid, self.machine.uid, self.now)
        self.repo.now.return_value = self.now
        self.repo.agent.return_value = self.agent
        self.repo.runtime.return_value = self.runtime
        self.repo.machine.return_value = self.machine
        self.repo.open_for_runtime.return_value = None
        self.repo.open_for_machine.return_value = ()
        self.repo.can_reactivate_runtime.return_value = False
        self.repo.has_enrolled_key.return_value = False

    @contextmanager
    def transaction(self, *, read_only=False):
        self.events.begin(read_only)
        try:
            yield
        except BaseException:
            self.events.rollback()
            raise
        else:
            self.events.commit()

    def test_create_inputs_yield_validated_views_and_repository_gets_native_values(self):
        agent = self.service.register_agent(RegisterIdentity(name="New Agent"), self.fence)
        runtime = self.service.register_runtime(
            RegisterRuntime(agent_uid=self.agent.uid, name="New Runtime"), self.fence,
        )
        machine = self.service.register_machine(
            RegisterMachine(name="New Machine", operating_system="Fixture OS"), self.fence,
        )
        for result, write, view, native in (
            (agent, self.repo.add_agent, AgentView, Agent),
            (runtime, self.repo.add_runtime, RuntimeView, AgentRuntime),
            (machine, self.repo.add_machine, MachineView, Machine),
        ):
            with self.subTest(model=view):
                self.assertIs(type(result), view)
                record = write.call_args.args[0]
                self.assertIs(type(record), native)
                self.assertEqual(result, view.model_validate(record))
                with self.assertRaises(ValidationError):
                    result.name = "No mutation"
        self.assertEqual(runtime.agent_uid, self.agent.uid)
        self.assertEqual(machine.registered_at, self.now)
        self.assertEqual(machine.operating_system, "Fixture OS")

    def test_reads_return_views_including_nested_machine_history(self):
        self.repo.agents.return_value = (self.agent,)
        self.repo.machines.return_value = (self.machine,)
        self.repo.runtimes.return_value = (self.runtime,)
        self.repo.history.return_value = (self.interval,)
        self.repo.machine_history.return_value = ((self.interval, self.runtime),)
        for selector, uid, view, many in (
            ("agents", None, AgentView, True),
            ("agent", self.agent.uid, AgentView, False),
            ("machines", None, MachineView, True),
            ("machine", self.machine.uid, MachineView, False),
            ("runtimes", self.agent.uid, RuntimeView, True),
            ("runtime", self.runtime.uid, RuntimeView, False),
            ("history", self.runtime.uid, AssociationView, True),
            ("machine_history", self.machine.uid, MachineAssociationView, True),
        ):
            with self.subTest(selector=selector):
                self.events.reset_mock()
                result = self.service.read(RegistryRead(resource=selector, uid=uid), self.fence)
                if many:
                    self.assertIs(type(result), tuple)
                    item, = result
                else:
                    item = result
                self.assertIs(type(item), view)
                self.events.begin.assert_called_once_with(True)
                self.fence.authority.require_in_scope.assert_called_once_with(
                    self.fence.prepare_final.return_value, self.fence.digest, lock=False,
                )
                self.repo.serialize.assert_not_called()
                if selector == "machine_history":
                    self.assertEqual(item.runtime, RuntimeView.model_validate(self.runtime))
                    self.assertEqual(item.association, AssociationView.model_validate(self.interval))

    def test_lifecycle_and_association_return_validated_views_from_native_policy(self):
        change = LifecycleChange(uid=self.machine.uid, action=LifecycleAction.SUSPEND)
        machine = self.service.change_machine(change, self.fence)
        self.assertIs(type(machine), MachineView)
        self.assertIs(machine.status, RegistryStatus.SUSPENDED)
        self.repo.set_machine.assert_called_once_with(self.machine.uid, RegistryStatus.SUSPENDED, None)

        target = RegistryTarget(uid=self.runtime.uid)
        associated = self.service.change_association(
            target, AssociateMachine(machine_uid=self.machine.uid), self.fence,
        )
        self.assertIs(type(associated), AssociationView)
        self.assertEqual(associated.machine_uid, self.machine.uid)
        self.repo.open_for_runtime.return_value = self.repo.add_association.call_args.args[0]
        self.assertIs(type(self.repo.open_for_runtime.return_value), RuntimeMachineAssociation)
        closed = self.service.change_association(target, CloseAssociation(expected_uid=associated.uid), self.fence)
        self.assertEqual(closed.uid, associated.uid)
        self.assertIsNone(associated.ended_at)
        self.assertEqual(closed.ended_at, self.now)

    def test_unvalidated_instances_cannot_bypass_the_service_boundary(self):
        for call in (
            lambda: self.service.register_agent(RegisterIdentity.model_construct(name=" "), self.fence),
            lambda: self.service.register_runtime(
                RegisterRuntime.model_construct(name="Valid", agent_uid=UUID(int=0)), self.fence,
            ),
            lambda: self.service.change_machine(
                LifecycleChange.model_construct(uid=self.machine.uid, action="unknown"), self.fence,
            ),
            lambda: self.service.change_association(
                RegistryTarget(uid=self.runtime.uid), CloseAssociation.model_construct(expected_uid="bad"), self.fence,
            ),
        ):
            self.events.reset_mock()
            with self.assertRaises(ValidationError):
                call()
            self.assertEqual([event[0] for event in self.events.mock_calls], [
                "fence.prepare_final", "begin", "fence.require_final", "repo.serialize",
                "fence.require_final", "rollback", "fence.record_failure",
            ])
        with self.assertRaises(ValidationError):
            self.service.read(RegistryRead.model_construct(resource="machine"), self.fence)
        self.repo.machine.assert_not_called()

    def test_reads_preserve_not_found_and_sanitize_invalid_repository_values(self):
        request = RegistryRead(resource="agent", uid=self.agent.uid)
        self.repo.agent.return_value = None
        with self.assertRaises(RegistryNotFoundError):
            self.service.read(request, self.fence)
        self.repo.agent.return_value = Agent(self.agent.uid, " Invalid ")
        with self.assertRaises(PersistenceError):
            self.service.read(request, self.fence)
