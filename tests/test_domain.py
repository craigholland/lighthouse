"""Focused domain checks using only the standard library."""

import unittest
from dataclasses import FrozenInstanceError, fields, MISSING, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID

from src.backend.domain.agent import Agent
from src.backend.domain.agent_runtime import AgentRuntime
from src.backend.domain.machine import Machine
from src.backend.domain.permissions import Message, Permission
from src.backend.domain.project import Project
from src.backend.domain.project_role import ProjectRole
from src.backend.domain.registry_lifecycle import AssociationCloseReason, RegistryStatus, RuntimeStatus
from src.backend.domain.runtime_machine_association import RuntimeMachineAssociation


class DomainModelTests(unittest.TestCase):
    def test_local_record_identity_names_have_no_legacy_aliases(self):
        expected = {Project: ("uid", "repo_account_uid"), Agent: ("uid",), ProjectRole: ("uid", "project_uid")}
        for model, names in expected.items():
            actual = {field.name for field in fields(model)}
            self.assertTrue(set(names) <= actual)
            self.assertTrue(actual.isdisjoint({"id", "project_id", "repo_account_id"}))

    def test_project_construction(self):
        project = Project(UUID(int=1), UUID(int=2), 101, "owner/repo", "Example", "A sample project")

        self.assertEqual(project.uid, UUID(int=1))
        self.assertEqual(project.repo_account_uid, UUID(int=2))
        self.assertEqual(project.github_repository_id, 101)
        self.assertEqual(project.name, "Example")
        self.assertEqual(project.description, "A sample project")
        self.assertEqual(project.github_repository, "owner/repo")

    def test_all_six_project_fields_are_required_without_native_validation(self):
        definitions = fields(Project)
        self.assertEqual([field.name for field in definitions], ["uid", "repo_account_uid", "github_repository_id", "github_repository", "name", "description"])
        self.assertTrue(all(field.default is MISSING and field.default_factory is MISSING for field in definitions))
        values = dict(uid=UUID(int=1), repo_account_uid=UUID(int=2), github_repository_id=1, github_repository="owner/repo", name="Example", description="")
        for field in values:
            with self.subTest(field=field), self.assertRaises(TypeError):
                Project(**{key:value for key,value in values.items() if key != field})
        self.assertEqual(Project(**(values | {"github_repository_id": -1})).github_repository_id, -1)

    def test_project_role_construction_and_permission_collection(self):
        role = ProjectRole(
            uid=UUID(int=2),
            project_uid=UUID(int=1),
            name="Reviewer",
            description="Reviews changes",
            responsibilities=("Review code", "Report findings"),
            permissions=frozenset({Message.send, Message.read}),
        )

        self.assertEqual(role.uid, UUID(int=2))
        self.assertEqual(role.project_uid, UUID(int=1))
        self.assertEqual(role.name, "Reviewer")
        self.assertEqual(role.description, "Reviews changes")
        self.assertEqual(role.responsibilities, ("Review code", "Report findings"))
        self.assertIsInstance(role.responsibilities, tuple)
        self.assertEqual(role.permissions, frozenset({Message.send, Message.read}))
        self.assertIsInstance(role.permissions, frozenset)
        self.assertIn(Message.send, role.permissions)
        self.assertNotIn(Message.acknowledge, role.permissions)
        self.assertTrue(all(isinstance(item, Permission) for item in role.permissions))

    def test_project_role_defaults(self):
        role = ProjectRole(UUID(int=2), UUID(int=1), "Reviewer", "Reviews changes")

        self.assertEqual(role.responsibilities, ())
        self.assertIsInstance(role.responsibilities, tuple)
        self.assertEqual(role.permissions, frozenset())
        self.assertIsInstance(role.permissions, frozenset)

    def test_agent_construction_is_independent_of_projects_and_roles(self):
        agent = Agent(UUID(int=3), "Example agent", "A globally registered agent")

        self.assertEqual(agent.uid, UUID(int=3))
        self.assertEqual(agent.name, "Example agent")
        self.assertEqual(agent.description, "A globally registered agent")
        self.assertEqual([field.name for field in fields(agent)], ["uid", "name", "description", "status"])
        self.assertEqual(agent.status.value, "active")

    def test_agent_description_defaults_to_empty(self):
        self.assertEqual(Agent(UUID(int=3), "Example agent").description, "")

    def test_models_are_immutable(self):
        models = (
            Project(UUID(int=1), UUID(int=2), 101, "owner/repo", "Example", "A sample project"),
            ProjectRole(UUID(int=2), UUID(int=1), "Reviewer", "Reviews changes"),
            Agent(UUID(int=3), "Example agent"),
        )
        for model in models:
            with self.subTest(model=type(model).__name__):
                with self.assertRaises(FrozenInstanceError):
                    model.name = "Changed"
                with self.assertRaises(FrozenInstanceError):
                    del model.name

    def test_models_are_slotted(self):
        models = (
            Project(UUID(int=1), UUID(int=2), 101, "owner/repo", "Example", "A sample project"),
            ProjectRole(UUID(int=2), UUID(int=1), "Reviewer", "Reviews changes"),
            Agent(UUID(int=3), "Example agent"),
        )
        for model in models:
            with self.subTest(model=type(model).__name__):
                self.assertFalse(hasattr(model, "__dict__"))


class MessagePermissionTests(unittest.TestCase):
    def test_permission_base_is_an_empty_string_enum(self):
        self.assertTrue(issubclass(Permission, StrEnum))
        self.assertEqual(list(Permission), [])

    def test_canonical_string_values(self):
        expected = (
            (Message.send, "message.send"),
            (Message.read, "message.read"),
            (Message.acknowledge, "message.acknowledge"),
        )
        for member, value in expected:
            with self.subTest(member=member.name):
                self.assertIsInstance(member, Permission)
                self.assertIsInstance(member, str)
                self.assertEqual(member.value, value)
                self.assertEqual(str(member), value)
                self.assertIs(Message(value), member)

    def test_descriptions(self):
        expected = (
            (Message.send, "Allows a project role to send messages to other project roles."),
            (Message.read, "Allows a project role to read messages addressed to it."),
            (Message.acknowledge, "Allows a project role to acknowledge message receipt."),
        )
        for member, description in expected:
            with self.subTest(member=member.name):
                self.assertEqual(member.description, description)

    def test_membership_and_names(self):
        self.assertEqual(list(Message), [Message.send, Message.read, Message.acknowledge])
        self.assertEqual(list(Message.__members__), ["send", "read", "acknowledge"])
        for member in Message:
            with self.subTest(member=member.name):
                self.assertIn(member, Message)
                self.assertIs(Message[member.name], member)
        with self.assertRaises(ValueError):
            Message("unknown")


class RegistryDomainTests(unittest.TestCase):
    def setUp(self):
        self.when = datetime(2026, 1, 1, tzinfo=UTC)
        self.agent = Agent(UUID(int=1), "Agent")
        self.runtime = AgentRuntime(UUID(int=2), self.agent.uid, "Runtime")
        self.machine = Machine(UUID(int=3), "Machine", self.when)
        self.interval = RuntimeMachineAssociation(UUID(int=4), self.runtime.uid, self.machine.uid, self.when)

    def test_runtime_has_an_independent_uid_and_permanent_parent(self):
        self.assertEqual(self.runtime.uid, UUID(int=2))
        self.assertEqual(self.runtime.agent_uid, self.agent.uid)
        self.assertEqual(self.runtime.name, "Runtime")
        self.assertEqual(self.runtime.description, "")
        self.assertIs(self.runtime.status, RuntimeStatus.PENDING_ENROLLMENT)
        changed = replace(self.runtime, status=RuntimeStatus.SUSPENDED)
        self.assertEqual((changed.uid, changed.agent_uid), (self.runtime.uid, self.agent.uid))
        self.assertIs(self.runtime.status, RuntimeStatus.PENDING_ENROLLMENT)

    def test_machine_preserves_registration_and_retirement_instants(self):
        self.assertEqual(self.machine.uid, UUID(int=3))
        self.assertEqual(self.machine.name, "Machine")
        self.assertEqual((self.machine.description, self.machine.operating_system), ("", ""))
        self.assertIs(self.machine.status, RegistryStatus.ACTIVE)
        self.assertEqual(self.machine.registered_at, self.when)
        self.assertIsNone(self.machine.retired_at)
        end = self.when + timedelta(hours=1)
        retired = replace(self.machine, status=RegistryStatus.RETIRED, retired_at=end)
        self.assertEqual((retired.uid, retired.registered_at, retired.retired_at),
                         (self.machine.uid, self.when, end))
        self.assertIs(retired.status, RegistryStatus.RETIRED)
        self.assertIsNone(self.machine.retired_at)

    def test_closing_an_interval_preserves_its_identity_relationships_and_original(self):
        self.assertEqual(self.interval.uid, UUID(int=4))
        self.assertEqual(self.interval.runtime_uid, self.runtime.uid)
        self.assertEqual(self.interval.machine_uid, self.machine.uid)
        self.assertEqual(self.interval.started_at, self.when)
        self.assertIsNone(self.interval.ended_at)
        self.assertIsNone(self.interval.close_reason)
        end = self.when + timedelta(minutes=2)
        closed = replace(self.interval, ended_at=end, close_reason=AssociationCloseReason.REASSIGNED)
        self.assertEqual((closed.uid, closed.runtime_uid, closed.machine_uid, closed.started_at),
                         (self.interval.uid, self.runtime.uid, self.machine.uid, self.when))
        self.assertEqual(closed.ended_at, end)
        self.assertIs(closed.close_reason, AssociationCloseReason.REASSIGNED)
        self.assertIsNone(self.interval.ended_at)
        self.assertIsNone(self.interval.close_reason)

    def test_registry_values_are_slotted_and_all_record_fields_are_frozen(self):
        self.assertEqual(len({value.uid for value in (self.agent, self.runtime, self.machine, self.interval)}), 4)
        for value in (self.runtime, self.machine, self.interval):
            self.assertFalse(hasattr(value, "__dict__"))
            for field in fields(value):
                with self.subTest(model=type(value).__name__, field=field.name):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(value, field.name, None)
                    with self.assertRaises(FrozenInstanceError):
                        delattr(value, field.name)
