"""Check minimum role orchestration with explicit transactional storage fakes."""

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
import unittest
from uuid import uuid4

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.errors.messaging import CommunicationDeniedError
from src.backend.domain.errors.registry import RegistryConflictError
from src.backend.domain.permissions.message import Message as MessagePermission
from src.backend.domain.project import Project, ProjectState
from src.backend.domain.registry import AgentRuntime, RuntimeLifecycle
from src.backend.services.models.project_participation import ProjectRoleCreate, RoleAssignmentCreate
from src.backend.services.project_participation_service import ProjectParticipationService


class ParticipationStorage:
    """One fake worker scope; it models rollback, not PostgreSQL concurrency."""

    def __init__(self):
        self.project = Project(uuid4(), uuid4(), 7, "example/repo", "Example", "")
        self.runtimes = {}
        self.roles = {}
        self.assignments = {}
        self.audit = []
        self.fail_audit = False
        self.depth = 0

    @contextmanager
    def transaction(self, *, read_only=False):
        snapshot = (self.roles.copy(), self.assignments.copy(), self.audit.copy())
        self.depth += 1
        try:
            yield
        except Exception:
            self.roles, self.assignments, self.audit = snapshot
            raise
        finally:
            self.depth -= 1

    def get_project_state(self, uid, *, for_update=False):
        return self.project.state if self.project.uid == uid else None

    def get_runtime(self, uid, *, for_update=False):
        return self.runtimes.get(uid)

    def get_role(self, uid, *, for_update=False):
        return self.roles.get(uid)

    def list_roles(self, project_uid):
        return tuple(r for r in self.roles.values() if r.project_uid == project_uid)

    def get_role_assignment(self, role_uid):
        return next((a for a in self.assignments.values() if a.project_role_uid == role_uid and a.active), None)

    def get_runtime_assignment(self, runtime_uid):
        return next((a for a in self.assignments.values() if a.runtime_uid == runtime_uid and a.active), None)

    def add_role(self, role):
        assert self.depth
        self.roles[role.uid] = role

    def add_assignment(self, assignment):
        assert self.depth
        if self.get_role_assignment(assignment.project_role_uid) or self.get_runtime_assignment(assignment.runtime_uid):
            raise RegistryConflictError("occupied")
        self.assignments[assignment.uid] = assignment

    def get_assignment(self, uid, *, for_update=False):
        return self.assignments.get(uid)

    def save_assignment(self, assignment):
        assert self.depth
        self.assignments[assignment.uid] = assignment

    def append(self, record):
        assert self.depth
        if self.fail_audit:
            raise RuntimeError("audit unavailable")
        self.audit.append(record)


class ProjectParticipationTests(unittest.TestCase):
    def setUp(self):
        self.storage = ParticipationStorage()
        self.service = ProjectParticipationService(
            self.storage, self.storage, self.storage,
            clock=lambda: datetime(2026, 12, 6, 18, tzinfo=UTC),
        )
        self.owner = OwnerAuthority()

    def role(self, name):
        return self.service.create_role(ProjectRoleCreate(
            project_uid=self.storage.project.uid, name=name,
            permissions=frozenset(MessagePermission),
        ), owner=self.owner)

    def runtime(self, name, agent_uid=None):
        runtime = AgentRuntime(uuid4(), agent_uid or uuid4(), uuid4(), name, "codex")
        self.storage.runtimes[runtime.uid] = runtime
        return runtime

    def assign(self, role, runtime):
        return self.service.assign(RoleAssignmentCreate(
            project_role_uid=role.uid, runtime_uid=runtime.uid,
        ), owner=self.owner)

    def test_four_reference_occupants_have_distinct_assignments_and_no_session_requirement(self):
        agent_uid = uuid4()
        scenario = (
            ("Codex A", "Lead Engineer", agent_uid),
            ("Dot", "Implementation Engineer 1", None),
            ("Codex B", "Implementation Engineer 2", agent_uid),
            ("Claude Code", "Architect", None),
        )
        assignments = [self.assign(self.role(role), self.runtime(runtime, agent))
                       for runtime, role, agent in scenario]
        self.assertEqual(len({a.uid for a in assignments}), 4)
        self.assertEqual(len({a.runtime_uid for a in assignments}), 4)
        self.assertEqual(len(self.service.snapshot(self.storage.project.uid).assignments), 4)
        self.assertEqual(len(self.storage.audit), 8)

    def test_occupied_role_or_runtime_cannot_be_silently_displaced(self):
        role, other = self.role("Lead"), self.role("Engineer")
        runtime, replacement = self.runtime("A"), self.runtime("B")
        original = self.assign(role, runtime)
        self.assertEqual(self.assign(role, runtime), original)
        for occupied_role, occupied_runtime in ((role, replacement), (other, runtime)):
            with self.assertRaises(RegistryConflictError):
                self.assign(occupied_role, occupied_runtime)
        self.assertEqual(tuple(self.storage.assignments.values()), (original,))
        self.assertEqual(len(self.storage.audit), 3)

    def test_inactive_project_and_suspended_runtime_refuse_new_occupancy(self):
        role, runtime = self.role("Lead"), self.runtime("A")
        self.storage.runtimes[runtime.uid] = replace(runtime, lifecycle=RuntimeLifecycle.SUSPENDED)
        with self.assertRaises(CommunicationDeniedError):
            self.assign(role, runtime)
        self.storage.runtimes[runtime.uid] = runtime
        self.storage.project = replace(self.storage.project, state=ProjectState.INACTIVE)
        with self.assertRaises(CommunicationDeniedError):
            self.assign(role, runtime)
        with self.assertRaises(CommunicationDeniedError):
            self.role("Another")
        self.assertEqual(len(self.service.snapshot(self.storage.project.uid).roles), 1)

    def test_audit_failure_rolls_back_assignment(self):
        role, runtime = self.role("Lead"), self.runtime("A")
        self.storage.fail_audit = True
        with self.assertRaisesRegex(RuntimeError, "audit unavailable"):
            self.assign(role, runtime)
        self.assertEqual(self.storage.assignments, {})
        self.assertEqual(len(self.storage.audit), 1)


if __name__ == "__main__":
    unittest.main()
