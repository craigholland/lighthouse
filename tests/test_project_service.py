"""Project boundary and CRUD behavior with test-owned storage."""

from tests.transaction_fakes import NoopTransactions

import unittest
from dataclasses import FrozenInstanceError, replace
from uuid import UUID
from types import SimpleNamespace

from pydantic import ValidationError

from src.backend.domain.administration import OwnerAuthority
from src.backend.domain.project import Project, ProjectState
from src.backend.services.models.project import ProjectCreate, ProjectModel, ProjectUpdate
from src.backend.services.contracts.project_repository import ProjectRepository
from src.backend.domain.errors.project import (ProjectNotFoundError, DuplicateRepositoryError, ProjectRepoAccountNotFoundError, ProjectAssociationError)
from src.backend.services.project_service import ProjectService


class MemoryProjectRepository:
    """A dictionary-backed test double; no production persistence is selected."""

    def __init__(self):
        self.projects: dict[UUID, Project] = {}
        self.accounts = {UUID(int=2), UUID(int=3)}
        self.added: list[Project] = []
        self.saved: list[Project] = []

    def add(self, project: Project) -> None:
        if type(project.github_repository_id) is not int or not 0 < project.github_repository_id <= 2**63-1:
            raise ValueError("invalid repository identity")
        if any(row.github_repository_id == project.github_repository_id for row in self.projects.values()):
            raise DuplicateRepositoryError(project.github_repository_id)
        if project.uid in self.projects:
            raise ValueError("duplicate local identity")
        if project.repo_account_uid not in self.accounts:
            raise ProjectRepoAccountNotFoundError(project.repo_account_uid)
        self.projects[project.uid] = project
        self.added.append(project)

    def get(self, project_uid: UUID, *, for_update=False) -> Project | None:
        return self.projects.get(project_uid)

    def list(self) -> tuple[Project, ...]:
        return tuple(self.projects.values())

    def save(self, project: Project) -> None:
        if type(project.github_repository_id) is not int or not 0 < project.github_repository_id <= 2**63-1:
            raise ValueError("invalid repository identity")
        existing = self.projects.get(project.uid)
        if existing is None:
            raise ProjectNotFoundError(project.uid)
        if (project.repo_account_uid, project.github_repository_id, project.github_repository) != (existing.repo_account_uid, existing.github_repository_id, existing.github_repository):
            raise ProjectAssociationError(project.uid)
        self.projects[project.uid] = project
        self.saved.append(project)

    def delete(self, project_uid: UUID) -> bool:
        return self.projects.pop(project_uid, None) is not None

    def save_state(self, project):
        existing = self.projects.get(project.uid)
        if existing is None:
            raise ProjectNotFoundError(project.uid)
        if replace(project, state=existing.state) != existing:
            raise ProjectAssociationError(project.uid)
        self.projects[project.uid] = project


class ProjectModelTests(unittest.TestCase):
    def setUp(self):
        self.values = dict(repo_account_uid=UUID(int=2), github_repository_id=101, name="Example", description="", github_repository="owner/repo")

    def test_valid_create_trims_only_name_and_repository(self):
        model = ProjectCreate(
            repo_account_uid=UUID(int=2), github_repository_id=101, name="  Example \t", description="  retained \n", github_repository=" owner/repo \n"
        )
        self.assertEqual(model.name, "Example")
        self.assertEqual(model.description, "  retained \n")
        self.assertEqual(model.github_repository, "owner/repo")

    def test_empty_description_is_valid(self):
        self.assertEqual(ProjectCreate(**self.values).description, "")

    def test_every_descriptive_field_is_required(self):
        for field in self.values:
            with self.subTest(field=field), self.assertRaises(ValidationError):
                ProjectCreate(**{key: value for key, value in self.values.items() if key != field})

    def test_every_descriptive_field_rejects_null_and_non_strings(self):
        for field in ("name", "description", "github_repository"):
            for value in (None, 1, True, b"text", [], {}):
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                    ProjectCreate(**(self.values | {field: value}))

    def test_blank_names_are_rejected(self):
        for name in ("", " ", "\t\n"):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                ProjectCreate(**(self.values | {"name": name}))

    def test_malformed_repository_references_are_rejected(self):
        for repository in ("", "repo", "/repo", "owner/", "a/b/c", "a//b", "a /b", "a/b c"):
            with self.subTest(repository=repository), self.assertRaises(ValidationError):
                ProjectCreate(**(self.values | {"github_repository": repository}))

    def test_no_speculative_name_or_repository_length_limits(self):
        model = ProjectCreate(
            repo_account_uid=UUID(int=2), github_repository_id=101, name="N" * 500, description="", github_repository=f"{'O' * 500}/{'R' * 500}"
        )
        self.assertEqual(len(model.name), 500)

    def test_both_models_reject_extra_fields(self):
        for model_type, values in (
            (ProjectCreate, self.values),
            (ProjectModel, self.values | {"uid": UUID(int=1)}),
        ):
            with self.subTest(model=model_type), self.assertRaises(ValidationError):
                model_type(**(values | {"unexpected": "value"}))

    def test_both_models_are_frozen(self):
        models = (ProjectCreate(**self.values), ProjectModel(uid=UUID(int=1), **self.values))
        for model in models:
            for field in type(model).model_fields:
                with self.subTest(model=type(model), field=field):
                    with self.assertRaises(ValidationError):
                        setattr(model, field, getattr(model, field))
                    with self.assertRaises(ValidationError):
                        delattr(model, field)

    def test_output_model_inherits_input_validation(self):
        for field, value in (("name", " "), ("description", None), ("github_repository", "bad")):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                ProjectModel(uid=UUID(int=1), **(self.values | {field: value}))

    def test_output_uuid_is_required_and_validated(self):
        with self.assertRaises(ValidationError):
            ProjectModel(**self.values)
        for value in (None, "not-a-uuid", 1):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                ProjectModel(uid=value, **self.values)
        self.assertEqual(ProjectModel(uid=str(UUID(int=1)), **self.values).uid, UUID(int=1))

    def test_output_model_validates_domain_attributes(self):
        domain = Project(uid=UUID(int=1), **self.values)
        model = ProjectModel.model_validate(domain)
        self.assertEqual(model.model_dump(), self.values | {"uid": domain.uid})
        self.assertIsInstance(model, ProjectModel)
        self.assertIsNot(model, domain)

    def test_repository_id_is_strict_positive_signed_64_bit_for_input_and_output(self):
        for model_type, values in ((ProjectCreate, self.values), (ProjectModel, self.values | {"uid": UUID(int=1)})):
            for number in (1, 9007199254740993, 2**63-1):
                with self.subTest(model=model_type, number=number):
                    model = model_type(**(values | {"github_repository_id": number}))
                    self.assertIs(type(model.github_repository_id), int)
                    self.assertEqual(model.model_dump()["github_repository_id"], number)
            for number in (None, 0, -1, True, False, 1.0, 1.5, "1", 2**63):
                with self.subTest(model=model_type, number=number), self.assertRaises(ValidationError):
                    model_type(**(values | {"github_repository_id": number}))

    def test_repo_account_uuid_is_required_and_validated(self):
        for value in (None, "bad", 1, True):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                ProjectCreate(**(self.values | {"repo_account_uid": value}))
        self.assertEqual(ProjectCreate(**(self.values | {"repo_account_uid": str(UUID(int=2))})).repo_account_uid, UUID(int=2))

    def test_update_requires_both_descriptive_fields_and_rejects_association(self):
        values = dict(name=" Name ", description="")
        update = ProjectUpdate(**values)
        self.assertEqual(update.model_dump(), dict(name="Name", description=""))
        for field in values:
            with self.subTest(field=field), self.assertRaises(ValidationError):
                ProjectUpdate(**{key: value for key, value in values.items() if key != field})
        for field, value in (("uid", UUID(int=1)), ("repo_account_uid", UUID(int=2)), ("github_repository_id", 1), ("github_repository", "owner/other")):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                ProjectUpdate(**(values | {field: value}))
        for changes in ({"name": " "}, {"name": None}, {"description": None}, {"description": 1}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                ProjectUpdate(**(values | changes))
        with self.assertRaises(ValidationError):
            update.name = "Changed"


class ProjectServiceTests(unittest.TestCase):
    def setUp(self):
        self.repository = MemoryProjectRepository()
        repository: ProjectRepository = self.repository
        self.audits = []
        self.owner = OwnerAuthority()
        self.service = ProjectService(repository, transactions=NoopTransactions(), audit=SimpleNamespace(append=self.audits.append))
        self.input = ProjectCreate(repo_account_uid=UUID(int=2), github_repository_id=101, name="Example", description="", github_repository="owner/repo")

    def test_create_from_model_translates_to_domain_storage_and_output(self):
        result = self.service.create(self.input)
        stored = self.repository.get(result.uid)
        self.assertIsInstance(result, ProjectModel)
        self.assertIsInstance(stored, Project)
        self.assertEqual(stored, Project(result.uid, UUID(int=2), 101, "owner/repo", "Example", ""))
        self.assertEqual(self.repository.added, [stored])
        self.assertEqual(result.model_dump(exclude={"uid"}), self.input.model_dump())

    def test_create_from_fields_uses_the_canonical_model_path(self):
        calls = []

        class TracingService(ProjectService):
            def create(self, *args, **kwargs):
                calls.append((args, kwargs))
                return super().create(*args, **kwargs)

        result = TracingService(self.repository, NoopTransactions()).create(
            repo_account_uid=UUID(int=2), github_repository_id=101, name=" Example ", description="", github_repository=" owner/repo "
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], ((self.input,), {}))
        self.assertEqual(len(self.repository.added), 1)
        self.assertEqual(result.name, "Example")
        self.assertEqual(result.github_repository, "owner/repo")

    def test_create_generates_new_version_seven_ids(self):
        first = self.service.create(self.input)
        second = self.service.create(self.input.model_copy(update={"github_repository_id":102}))
        self.assertIsInstance(first.uid, UUID)
        self.assertEqual(first.uid.version, 7)
        self.assertEqual(second.uid.version, 7)
        self.assertNotEqual(first.uid, second.uid)

    def test_create_does_not_copy_an_output_models_id(self):
        supplied = ProjectModel(uid=UUID(int=1), **self.input.model_dump())
        result = self.service.create(supplied)
        self.assertNotEqual(result.uid, supplied.uid)
        self.assertEqual(result.uid.version, 7)

    def test_incomplete_field_calls_are_rejected_before_storage(self):
        values = self.input.model_dump()
        for field in values:
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.service.create(**{key: value for key, value in values.items() if key != field})
        with self.assertRaises(ValidationError):
            self.service.create()
        self.assertEqual(self.repository.list(), ())

    def test_mixed_and_invalid_model_arguments_are_rejected_before_storage(self):
        with self.assertRaises(TypeError):
            self.service.create(self.input, name="Other")
        with self.assertRaises(TypeError):
            self.service.create(self.input, **self.input.model_dump())
        with self.assertRaises(TypeError):
            self.service.create("invalid")
        self.assertEqual(self.repository.list(), ())

    def test_invalid_individual_fields_are_rejected_before_storage(self):
        for changes in ({"name": " "}, {"description": None}, {"unexpected": "field"}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.service.create(**(self.input.model_dump() | changes))
        self.assertEqual(self.repository.list(), ())

    def test_get_returns_output_model_and_missing_returns_none(self):
        self.assertIsNone(self.service.get(UUID(int=1)))
        created = self.service.create(self.input)
        self.assertEqual(self.service.get(created.uid), created)
        self.assertIsInstance(self.service.get(created.uid), ProjectModel)

    def test_list_returns_a_tuple_in_repository_order(self):
        self.assertEqual(self.service.list(), ())
        first = self.service.create(repo_account_uid=UUID(int=2), github_repository_id=101, name="Z", description="", github_repository="owner/z")
        second = self.service.create(repo_account_uid=UUID(int=2), github_repository_id=102, name="A", description="", github_repository="owner/a")
        self.assertEqual(self.service.list(), (first, second))
        self.assertIsInstance(self.service.list(), tuple)
        self.assertTrue(all(isinstance(project, ProjectModel) for project in self.service.list()))

    def test_update_fully_replaces_fields_and_preserves_uuid_and_original(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.uid)
        replacement = ProjectUpdate(name="New", description="Changed")
        updated = self.service.update(created.uid, replacement)
        stored = self.repository.get(created.uid)
        self.assertEqual(updated.uid, original.uid)
        self.assertEqual((updated.repo_account_uid, updated.github_repository_id, updated.github_repository),
                         (original.repo_account_uid, original.github_repository_id, original.github_repository))
        self.assertEqual(updated.model_dump(include={"name","description"}), replacement.model_dump())
        self.assertIsInstance(stored, Project)
        self.assertIsNot(stored, original)
        self.assertEqual(self.repository.saved, [stored])
        self.assertEqual(original, Project(created.uid, UUID(int=2), 101, "owner/repo", "Example", ""))
        self.assertEqual(self.service.get(created.uid), updated)
        with self.assertRaises(FrozenInstanceError):
            original.name = "Mutated"

    def test_update_can_replace_description_with_empty_string(self):
        created = self.service.create(repo_account_uid=UUID(int=2), github_repository_id=101, name="Example", description="Old", github_repository="owner/repo")
        self.assertEqual(self.service.update(created.uid, ProjectUpdate(name=self.input.name, description=self.input.description)).description, "")

    def test_update_missing_project_raises_without_saving(self):
        with self.assertRaises(ProjectNotFoundError):
            self.service.update(UUID(int=1), ProjectUpdate(name="Example", description=""))
        self.assertEqual(self.repository.saved, [])

    def test_delete_reactivate_preserves_identity_and_audits_only_actual_changes(self):
        first = self.service.create(self.input)
        second = self.service.create(self.input.model_copy(update={"github_repository_id":102}))
        self.assertIsNone(self.service.delete(first.uid, owner=self.owner))
        self.assertEqual(self.service.get(first.uid).state, ProjectState.INACTIVE)
        self.assertEqual(len(self.service.list()), 2)
        self.assertEqual(self.service.get(second.uid).state, ProjectState.ACTIVE)
        self.service.delete(first.uid, owner=self.owner)
        self.assertEqual(len(self.audits), 1)
        self.assertEqual(self.service.reactivate(first.uid, owner=self.owner), first)
        self.assertEqual(self.service.reactivate(first.uid, owner=self.owner), first)
        self.assertEqual(len(self.audits), 2)
        with self.assertRaises(DuplicateRepositoryError):
            self.service.create(self.input)

    def test_delete_missing_project_raises(self):
        with self.assertRaises(ProjectNotFoundError):
            self.service.delete(UUID(int=1), owner=self.owner)

    def test_workspace_filter_does_not_hide_inactive_registration_from_all_state_reads(self):
        retained = self.service.create(self.input)
        active = self.service.create(self.input.model_copy(update={"github_repository_id":102}))
        self.service.delete(retained.uid, owner=self.owner)
        self.assertEqual(self.service.list(state=ProjectState.ACTIVE), (active,))
        inactive = self.service.get(retained.uid)
        self.assertEqual(self.service.list(state=ProjectState.INACTIVE), (inactive,))
        self.assertEqual({row.uid for row in self.service.list()}, {retained.uid, active.uid})
        self.assertEqual(inactive.github_repository_id, retained.github_repository_id)

    def test_duplicate_repository_and_missing_owner_propagate_without_writes(self):
        first = self.service.create(self.input)
        for changes in ({"github_repository": "renamed/repo"}, {"repo_account_uid": UUID(int=3)}):
            with self.subTest(changes=changes), self.assertRaises(DuplicateRepositoryError) as raised:
                self.service.create(self.input.model_copy(update=changes))
            self.assertEqual(raised.exception.github_repository_id, 101)
        with self.assertRaises(ProjectRepoAccountNotFoundError) as raised:
            self.service.create(self.input.model_copy(update={"repo_account_uid": UUID(int=9), "github_repository_id": 102}))
        self.assertEqual(raised.exception.repo_account_uid, UUID(int=9))
        self.assertEqual(self.service.list(), (first,))

    def test_update_rejects_creation_representation_instead_of_accepting_association(self):
        created = self.service.create(self.input)
        with self.assertRaises(TypeError):
            self.service.update(created.uid, self.input)
        self.assertEqual(self.service.get(created.uid), created)

    def test_missing_during_save_preserves_application_error(self):
        created = self.service.create(self.input)
        original_save = self.repository.save
        def deleted_before_save(project):
            self.repository.delete(project.uid)
            original_save(project)
        self.repository.save = deleted_before_save
        with self.assertRaises(ProjectNotFoundError):
            self.service.update(created.uid, ProjectUpdate(name="New", description=""))

    def test_memory_repository_rejects_duplicate_local_uuid_and_reassignment_and_missing_save(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.uid)
        with self.assertRaises(ValueError):
            self.repository.add(replace(original, github_repository_id=102))
        for changes in ({"repo_account_uid": UUID(int=3)}, {"github_repository_id":102}, {"github_repository":"owner/other"}):
            with self.subTest(changes=changes), self.assertRaises(ProjectAssociationError):
                self.repository.save(replace(original, name="Changed", **changes))
        self.assertEqual(self.repository.get(created.uid), original)
        with self.assertRaises(ProjectNotFoundError):
            self.repository.save(replace(original, uid=UUID(int=99)))
        for value in (True, 101.0, "101"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.repository.save(replace(original, github_repository_id=value, name="Rejected"))
        self.assertEqual(self.repository.get(created.uid), original)

    def test_operational_errors_are_not_absence_or_duplicate(self):
        def fail(*args, **kwargs):
            raise OSError("test-owned storage failure")
        created = self.service.create(self.input)
        for method, operation in (("add", lambda: self.service.create(self.input)), ("get", lambda: self.service.get(UUID(int=1))), ("list", self.service.list), ("save_state", lambda: self.service.delete(created.uid, owner=self.owner))):
            original = getattr(self.repository, method)
            setattr(self.repository, method, fail)
            with self.subTest(method=method), self.assertRaises(OSError):
                operation()
            setattr(self.repository, method, original)
