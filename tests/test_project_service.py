"""Project boundary and CRUD behavior with test-owned storage."""

import unittest
from dataclasses import FrozenInstanceError
from uuid import UUID

from pydantic import ValidationError

from src.backend.domain.project import Project
from src.backend.services.models.project import ProjectCreate, ProjectModel
from src.backend.services.contracts.project_repository import ProjectRepository
from src.backend.domain.errors.project import ProjectNotFoundError
from src.backend.services.project_service import ProjectService


class MemoryProjectRepository:
    """A dictionary-backed test double; no production persistence is selected."""

    def __init__(self):
        self.projects: dict[UUID, Project] = {}
        self.added: list[Project] = []
        self.saved: list[Project] = []

    def add(self, project: Project) -> None:
        self.projects[project.id] = project
        self.added.append(project)

    def get(self, project_id: UUID) -> Project | None:
        return self.projects.get(project_id)

    def list(self) -> tuple[Project, ...]:
        return tuple(self.projects.values())

    def save(self, project: Project) -> None:
        self.projects[project.id] = project
        self.saved.append(project)

    def delete(self, project_id: UUID) -> bool:
        return self.projects.pop(project_id, None) is not None


class ProjectModelTests(unittest.TestCase):
    def setUp(self):
        self.values = dict(name="Example", description="", github_repository="owner/repo")

    def test_valid_create_trims_only_name_and_repository(self):
        model = ProjectCreate(
            name="  Example \t", description="  retained \n", github_repository=" owner/repo \n"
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
        for field in self.values:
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
            name="N" * 500, description="", github_repository=f"{'O' * 500}/{'R' * 500}"
        )
        self.assertEqual(len(model.name), 500)

    def test_both_models_reject_extra_fields(self):
        for model_type, values in (
            (ProjectCreate, self.values),
            (ProjectModel, self.values | {"id": UUID(int=1)}),
        ):
            with self.subTest(model=model_type), self.assertRaises(ValidationError):
                model_type(**(values | {"unexpected": "value"}))

    def test_both_models_are_frozen(self):
        models = (ProjectCreate(**self.values), ProjectModel(id=UUID(int=1), **self.values))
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
                ProjectModel(id=UUID(int=1), **(self.values | {field: value}))

    def test_output_uuid_is_required_and_validated(self):
        with self.assertRaises(ValidationError):
            ProjectModel(**self.values)
        for value in (None, "not-a-uuid", 1):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                ProjectModel(id=value, **self.values)
        self.assertEqual(ProjectModel(id=str(UUID(int=1)), **self.values).id, UUID(int=1))

    def test_output_model_validates_domain_attributes(self):
        domain = Project(id=UUID(int=1), **self.values)
        model = ProjectModel.model_validate(domain)
        self.assertEqual(model.model_dump(), self.values | {"id": domain.id})
        self.assertIsInstance(model, ProjectModel)
        self.assertIsNot(model, domain)


class ProjectServiceTests(unittest.TestCase):
    def setUp(self):
        self.repository = MemoryProjectRepository()
        repository: ProjectRepository = self.repository
        self.service = ProjectService(repository)
        self.input = ProjectCreate(name="Example", description="", github_repository="owner/repo")

    def test_create_from_model_translates_to_domain_storage_and_output(self):
        result = self.service.create(self.input)
        stored = self.repository.get(result.id)
        self.assertIsInstance(result, ProjectModel)
        self.assertIsInstance(stored, Project)
        self.assertEqual(stored, Project(result.id, "Example", "", "owner/repo"))
        self.assertEqual(self.repository.added, [stored])
        self.assertEqual(result.model_dump(exclude={"id"}), self.input.model_dump())

    def test_create_from_fields_uses_the_canonical_model_path(self):
        calls = []

        class TracingService(ProjectService):
            def create(self, *args, **kwargs):
                calls.append((args, kwargs))
                return super().create(*args, **kwargs)

        result = TracingService(self.repository).create(
            name=" Example ", description="", github_repository=" owner/repo "
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1], ((self.input,), {}))
        self.assertEqual(len(self.repository.added), 1)
        self.assertEqual(result.name, "Example")
        self.assertEqual(result.github_repository, "owner/repo")

    def test_create_generates_new_version_four_ids(self):
        first = self.service.create(self.input)
        second = self.service.create(self.input)
        self.assertIsInstance(first.id, UUID)
        self.assertEqual(first.id.version, 4)
        self.assertEqual(second.id.version, 4)
        self.assertNotEqual(first.id, second.id)

    def test_create_does_not_copy_an_output_models_id(self):
        supplied = ProjectModel(id=UUID(int=1), **self.input.model_dump())
        result = self.service.create(supplied)
        self.assertNotEqual(result.id, supplied.id)
        self.assertEqual(result.id.version, 4)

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
        self.assertEqual(self.service.get(created.id), created)
        self.assertIsInstance(self.service.get(created.id), ProjectModel)

    def test_list_returns_a_tuple_in_repository_order(self):
        self.assertEqual(self.service.list(), ())
        first = self.service.create(name="Z", description="", github_repository="owner/z")
        second = self.service.create(name="A", description="", github_repository="owner/a")
        self.assertEqual(self.service.list(), (first, second))
        self.assertIsInstance(self.service.list(), tuple)
        self.assertTrue(all(isinstance(project, ProjectModel) for project in self.service.list()))

    def test_update_fully_replaces_fields_and_preserves_uuid_and_original(self):
        created = self.service.create(self.input)
        original = self.repository.get(created.id)
        replacement = ProjectCreate(name="New", description="Changed", github_repository="new/repo")
        updated = self.service.update(created.id, replacement)
        stored = self.repository.get(created.id)
        self.assertEqual(updated.id, original.id)
        self.assertEqual(updated.model_dump(exclude={"id"}), replacement.model_dump())
        self.assertIsInstance(stored, Project)
        self.assertIsNot(stored, original)
        self.assertEqual(self.repository.saved, [stored])
        self.assertEqual(original, Project(created.id, "Example", "", "owner/repo"))
        self.assertEqual(self.service.get(created.id), updated)
        with self.assertRaises(FrozenInstanceError):
            original.name = "Mutated"

    def test_update_can_replace_description_with_empty_string(self):
        created = self.service.create(name="Example", description="Old", github_repository="owner/repo")
        self.assertEqual(self.service.update(created.id, self.input).description, "")

    def test_update_missing_project_raises_without_saving(self):
        with self.assertRaises(ProjectNotFoundError):
            self.service.update(UUID(int=1), self.input)
        self.assertEqual(self.repository.saved, [])

    def test_delete_removes_only_selected_project_and_returns_none(self):
        first = self.service.create(self.input)
        second = self.service.create(self.input)
        self.assertIsNone(self.service.delete(first.id))
        self.assertIsNone(self.service.get(first.id))
        self.assertEqual(self.service.list(), (second,))
        with self.assertRaises(ProjectNotFoundError):
            self.service.delete(first.id)

    def test_delete_missing_project_raises(self):
        with self.assertRaises(ProjectNotFoundError):
            self.service.delete(UUID(int=1))
