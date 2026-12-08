"""Check bounded lifecycle orchestration; fakes do not prove PostgreSQL/Redis."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import unittest
from uuid import uuid4

from src.backend.domain.errors.registry import NodeUnavailableError, RegistryConflictError
from src.backend.domain.errors.runtime_participation import RuntimeAccessDeniedError
from src.backend.domain.project import ProjectState
from src.backend.domain.registry import RuntimeLifecycle
from src.backend.domain.role_assignment import RoleAssignment
from src.backend.services.models.project_participation import RoleAssignmentReplace
from src.backend.services.models.runtime_participation import RuntimeAuthentication
from src.backend.services.registry_service import RegistryService
import tests.test_project_participation as roles
import tests.test_runtime_credentials as credentials
import tests.test_runtime_participation as runtime


class LifecycleContracts(unittest.TestCase):
    def test_actual_transition_time_advances_but_repeated_state_stays_a_noop(self):
        f = credentials.RuntimeCredentialTests()
        f.setUp()
        suspended = f.runtime.change_lifecycle(RuntimeLifecycle.SUSPENDED, f.now)
        self.assertIs(suspended.change_lifecycle(RuntimeLifecycle.SUSPENDED, f.now), suspended)
        for when in (f.now, f.now - timedelta(seconds=1)):
            with self.assertRaises(RegistryConflictError):
                suspended.change_lifecycle(RuntimeLifecycle.ENABLED, when)
        enabled = suspended.change_lifecycle(RuntimeLifecycle.ENABLED, f.now + timedelta(seconds=1))
        self.assertEqual(enabled.uid, suspended.uid)

    def setUp(self):
        self.f = credentials.RuntimeCredentialTests()
        self.f.setUp()
        f = self.f
        f.service.issue(f.runtime.uid, owner=f.owner)
        f.repository.get_installation = lambda: None
        f.repository.list_agents = lambda: ()
        f.repository.list_runtimes = lambda: (f.runtime,)
        self.cleanup_calls = []
        self.unavailable = False
        self.assignments = {}

        def cleanup(uid, at):
            self.assertFalse(f.in_scope)
            self.assertEqual(f.runtime.lifecycle, RuntimeLifecycle.SUSPENDED)
            self.cleanup_calls.append((uid, at))
            if self.unavailable:
                raise NodeUnavailableError()

        def save_assignment(value):
            self.assertTrue(f.in_scope)
            self.assignments[value.uid] = value

        self.sessions = SimpleNamespace(clear_runtime_authority=cleanup)
        participation = SimpleNamespace(
            get_runtime_assignment=lambda uid: next((a for a in self.assignments.values() if a.runtime_uid == uid and a.active), None),
            get_assignment=lambda uid, **kw: self.assignments.get(uid), save_assignment=save_assignment,
        )
        self.service = RegistryService(f.repository, f.transactions, f.audit, sessions=self.sessions,
                                       participation=participation, clock=lambda: f.now)

    def test_suspension_keeps_identity_key_occupancy_and_reactivation_requires_cleanup(self):
        f = self.f
        original = f.runtime
        assignment = RoleAssignment(uuid4(), uuid4(), original.uid, f.now)
        self.assignments[assignment.uid] = assignment
        self.unavailable = True
        self.service.suspend_runtime(original.uid, owner=f.owner)
        count = len(f.audits)
        self.service.suspend_runtime(original.uid, owner=f.owner)
        self.assertEqual(len(f.audits), count)
        self.assertEqual((f.runtime.uid, f.runtime.credential_ref), (original.uid, original.credential_ref))
        self.assertEqual(self.assignments[assignment.uid], assignment)
        with self.assertRaises(NodeUnavailableError):
            self.service.reactivate_runtime(original.uid, owner=f.owner)
        self.assertEqual(f.runtime.lifecycle, RuntimeLifecycle.SUSPENDED)
        self.unavailable = False
        f.now += timedelta(seconds=1)
        self.service.reactivate_runtime(original.uid, owner=f.owner)
        calls = len(self.cleanup_calls)
        self.service.reactivate_runtime(original.uid, owner=f.owner)
        self.assertEqual(len(self.cleanup_calls), calls)
        self.assertEqual((f.runtime.uid, f.runtime.credential_ref, f.runtime.lifecycle),
                         (original.uid, original.credential_ref, RuntimeLifecycle.ENABLED))

    def test_reactivation_revalidates_current_credential_after_node_io(self):
        f = self.f
        self.service.suspend_runtime(f.runtime.uid, owner=f.owner)
        self.sessions.clear_runtime_authority = lambda *args: setattr(f, "runtime", replace(f.runtime, credential_ref=uuid4()))
        with self.assertRaises(RegistryConflictError):
            self.service.reactivate_runtime(f.runtime.uid, owner=f.owner)
        self.assertEqual(f.runtime.lifecycle, RuntimeLifecycle.SUSPENDED)

    def test_retirement_is_terminal_revokes_key_and_retains_closed_assignment(self):
        f = self.f
        original = f.runtime
        assignment = RoleAssignment(uuid4(), uuid4(), original.uid, f.now)
        self.assignments[assignment.uid] = assignment
        self.service.retire_runtime(original.uid, owner=f.owner)
        count = len(f.audits)
        self.service.retire_runtime(original.uid, owner=f.owner)
        self.assertEqual(len(f.audits), count)
        self.assertEqual(f.runtime.uid, original.uid)
        self.assertEqual(f.runtime.lifecycle, RuntimeLifecycle.RETIRED)
        self.assertIsNone(f.runtime.credential_ref)
        self.assertIsNotNone(f.credentials[original.credential_ref].revoked_datetime)
        self.assertFalse(self.assignments[assignment.uid].active)
        with self.assertRaises(RegistryConflictError):
            self.service.reactivate_runtime(original.uid, owner=f.owner)
        with self.assertRaises(RegistryConflictError):
            self.service.suspend_runtime(original.uid, owner=f.owner)

    def test_role_replacement_failure_is_atomic_and_inactive_release_is_idempotent(self):
        f = roles.ProjectParticipationTests()
        f.setUp()
        a, b = f.runtime("A"), f.runtime("B")
        role_a, role_b = f.role("Lead"), f.role("Implementer")
        old, occupied = f.assign(role_a, a), f.assign(role_b, b)
        request = RoleAssignmentReplace(project_role_uid=role_a.uid, runtime_uid=b.uid, expected_assignment_uid=old.uid)
        before = f.storage.assignments.copy(), f.storage.audit.copy()
        with self.assertRaises(RegistryConflictError):
            f.service.replace_assignment(request, owner=f.owner)
        self.assertEqual((f.storage.assignments, f.storage.audit), before)
        free = f.runtime("C")
        request = request.model_copy(update={"runtime_uid": free.uid})
        f.storage.fail_audit = True
        with self.assertRaises(RuntimeError):
            f.service.replace_assignment(request, owner=f.owner)
        self.assertEqual((f.storage.assignments, f.storage.audit), before)
        f.storage.fail_audit = False
        replacement = f.service.replace_assignment(request, owner=f.owner)
        self.assertEqual(f.storage.get_role_assignment(role_a.uid), replacement)
        self.assertFalse(f.storage.assignments[old.uid].active)
        self.assertEqual(f.storage.assignments[occupied.uid], occupied)
        f.storage.project = f.storage.project.deactivate()
        released = f.service.release(replacement.uid, owner=f.owner)
        self.assertEqual(f.service.release(replacement.uid, owner=f.owner), released)
        self.assertEqual(f.storage.project.state, ProjectState.INACTIVE)


class SessionCleanupContracts(unittest.TestCase):
    def test_old_token_and_challenge_stay_invalid_after_reactivation_and_stale_clear_is_refused(self):
        f = runtime.RuntimeParticipationTests()
        f.setUp()
        session, _ = f.authenticate()
        challenge = f.service.begin_authentication(f.runtime.uid)
        f.runtime = f.runtime.change_lifecycle(RuntimeLifecycle.SUSPENDED, f.now)
        suspended_at = f.runtime.lifecycle_changed_datetime
        f.service.clear_runtime_authority(f.runtime.uid, suspended_at)
        f.runtime = f.runtime.change_lifecycle(RuntimeLifecycle.ENABLED, f.now + timedelta(seconds=1))
        with self.assertRaises(RuntimeAccessDeniedError):
            f.service.get_access(session.token.get_secret_value())
        with self.assertRaises(RuntimeAccessDeniedError):
            f.service.authenticate(RuntimeAuthentication(runtime_uid=f.runtime.uid, challenge_uid=challenge.uid,
                                                        signature=b"synthetic-signature"))
        fresh, _ = f.authenticate()
        with self.assertRaises(RegistryConflictError):
            f.service.clear_runtime_authority(f.runtime.uid, suspended_at)
        self.assertEqual(f.service.get_access(fresh.token.get_secret_value()).runtime_uid, f.runtime.uid)

    def test_access_resolved_before_clear_is_rejected_after_the_pause_cycle(self):
        f = runtime.RuntimeParticipationTests()
        f.setUp()
        session, _ = f.authenticate()
        original = f.service._authority

        def pause_after_authority(*args, **kwargs):
            authority = original(*args, **kwargs)
            f.runtime = f.runtime.change_lifecycle(RuntimeLifecycle.SUSPENDED, f.now)
            f.service.clear_runtime_authority(f.runtime.uid, f.runtime.lifecycle_changed_datetime)
            f.runtime = f.runtime.change_lifecycle(RuntimeLifecycle.ENABLED, f.now + timedelta(seconds=1))
            return authority

        f.service._authority = pause_after_authority
        with self.assertRaises(RuntimeAccessDeniedError):
            f.service.get_access(session.token.get_secret_value())
        f.service._authority = original
        fresh, _ = f.authenticate()
        self.assertEqual(fresh.runtime_uid, session.runtime_uid)


if __name__ == "__main__":
    unittest.main()
