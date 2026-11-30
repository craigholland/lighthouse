"""Repo Account domain/models and real service with test-owned storage."""

import unittest
from dataclasses import FrozenInstanceError, fields
from uuid import UUID, uuid4

from pydantic import ValidationError

from src.backend.domain.repo_account import RepoAccount
from src.backend.services.models.repo_account import RepoAccountCreate, RepoAccountModel
from src.backend.services.contracts.repo_account_repository import RepoAccountRepository
from src.backend.services.repo_account_service import RepoAccountService


class MemoryAccounts:
    def __init__(self):
        self.accounts: dict[UUID, RepoAccount] = {}

    def add(self, account: RepoAccount) -> None:
        if account.id in self.accounts or any(row.github_id == account.github_id for row in self.accounts.values()):
            raise ValueError("Duplicate account identity")
        self.accounts[account.id] = account

    def get(self, account_id: UUID) -> RepoAccount | None:
        return self.accounts.get(account_id)

    def list(self) -> tuple[RepoAccount, ...]:
        return tuple(self.accounts.values())


class RepoAccountServiceTests(unittest.TestCase):
    def setUp(self):
        self.repository = MemoryAccounts()
        repository: RepoAccountRepository = self.repository
        self.service = RepoAccountService(repository)
        self.values = dict(github_id=123, login="example-owner", account_type="user")

    def test_domain_is_frozen_slotted_with_only_approved_fields_and_default(self):
        account = RepoAccount(id=uuid4(), **self.values)
        self.assertEqual(account.label, "")
        self.assertFalse(hasattr(account, "__dict__"))
        self.assertEqual([field.name for field in fields(account)], ["id", "github_id", "login", "account_type", "label"])
        with self.assertRaises(FrozenInstanceError):
            account.login = "changed"
        with self.assertRaises((TypeError, AttributeError)):
            account.extra = True

    def test_valid_types_normalization_default_and_frozen_models(self):
        for account_type in ("user", "organization"):
            with self.subTest(account_type=account_type):
                account = RepoAccountCreate(**(self.values | {"account_type": account_type, "login": " owner \t", "label": " Work "}))
                self.assertEqual((account.login, account.label), ("owner", "Work"))
                with self.assertRaises(ValidationError):
                    account.label = "changed"
        self.assertEqual(RepoAccountCreate(**self.values).label, "")

    def test_required_fields_nulls_invalid_types_and_extra_fields(self):
        for field in self.values:
            values = self.values.copy()
            del values[field]
            with self.subTest(missing=field), self.assertRaises(ValidationError):
                RepoAccountCreate(**values)
        invalid = {
            "github_id": (None, True, False, 0, -1, 1.0, "123", b"123"),
            "login": (None, "", " \t\n ", 123, b"owner"),
            "label": (None, 123, b"Work"),
            "account_type": (None, "User", "Organization", "team", 123),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                    RepoAccountCreate(**(self.values | {field: value}))
        with self.assertRaises(ValidationError):
            RepoAccountCreate(**self.values, connected=True)

    def test_output_requires_uuid_and_converts_domain_attributes(self):
        domain = RepoAccount(id=uuid4(), **self.values)
        model = RepoAccountModel.model_validate(domain)
        self.assertEqual(model.id, domain.id)
        self.assertEqual(model.model_dump(), self.values | {"id": domain.id, "label": ""})
        for values in (self.values, self.values | {"id": None}, self.values | {"id": "broken"}, self.values | {"id": domain.id, "extra": True}):
            with self.subTest(values=values), self.assertRaises(ValidationError):
                RepoAccountModel(**values)
        with self.assertRaises(ValidationError):
            model.login = "changed"

    def test_create_get_list_translate_and_preserve_identity(self):
        self.assertEqual(self.service.list(), ())
        created = self.service.create(RepoAccountCreate(**self.values, label=" Work "))
        self.assertIsInstance(created, RepoAccountModel)
        self.assertEqual(created.id.version, 4)
        stored = self.repository.get(created.id)
        self.assertIsInstance(stored, RepoAccount)
        self.assertEqual(stored.github_id, 123)
        self.assertEqual(stored.label, "Work")
        self.assertEqual(self.service.get(created.id), created)
        second = self.service.create(RepoAccountCreate(github_id=456, login="org", account_type="organization"))
        self.assertNotEqual(created.id, second.id)
        self.assertEqual(self.service.list(), (created, second))
        self.assertIsNone(self.service.get(uuid4()))

    def test_same_external_identity_with_new_login_is_rejected_without_replacement(self):
        original = self.service.create(RepoAccountCreate(**self.values))
        with self.assertRaises(ValueError):
            self.service.create(RepoAccountCreate(**(self.values | {"login": "renamed"})))
        self.assertEqual(self.service.list(), (original,))


if __name__ == "__main__":
    unittest.main()
