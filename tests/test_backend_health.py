"""Verify process liveness, database readiness and unavailable protected capability."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import text

from src.backend.domain.errors.persistence import PersistenceError
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.infrastructure.database.sqlalchemy.session import Database
from src.backend.services.api.project_api import create_app
from tests.postgres_fixtures import PostgresTestCase


class LivenessTests(unittest.TestCase):
    def test_liveness_never_opens_database_and_shutdown_disposes_engine(self):
        settings=RuntimeSettings.from_environment(environment={
            'LIGHTHOUSE_DATABASE_URL':'postgresql+psycopg://synthetic/absent'})
        application=create_app(settings=settings)
        with patch.object(Database,'open',side_effect=AssertionError('No database work')),\
             patch.object(application.state.database,'dispose',wraps=application.state.database.dispose) as dispose:
            with TestClient(application,base_url='http://127.0.0.1') as client:
                result=client.get('/health/live')
                self.assertEqual(result.json(),{'status':'alive'})
                self.assertEqual(result.headers['cache-control'],'no-store')
            dispose.assert_called_once()

    def test_http_surface_is_health_only_and_keeps_host_guard(self):
        application = create_app("postgresql+psycopg://synthetic/absent")
        self.assertEqual({(route.path, frozenset(route.methods)) for route in application.routes}, {
            ("/health/live", frozenset({"GET"})),
            ("/health/ready", frozenset({"GET"})),
            ("/health/credentials", frozenset({"GET"})),
        })
        retired = (
            ("GET", "/api/projects"), ("GET", "/api/projects/sample"),
            ("GET", "/api/repo-accounts"), ("GET", "/api/repo-accounts/sample"),
            ("GET", "/api/github/configuration"), ("POST", "/api/github/authorizations"),
            ("GET", "/api/github/authorizations/sample"),
            ("POST", "/api/github/authorizations/sample/poll"),
            ("POST", "/api/github/authorizations/sample/cancel"),
            ("GET", "/api/github/authorizations/sample/candidates"),
            ("POST", "/api/github/authorizations/sample/candidates/refresh"),
            ("POST", "/api/github/authorizations/sample/registration"),
            ("POST", "/api/repo-accounts/sample/authorization/check"),
            ("POST", "/api/repo-accounts/sample/repositories"), ("POST", "/api/projects"),
        )
        with patch.object(Database, "open", side_effect=AssertionError("No database work")), \
             TestClient(application, base_url="http://127.0.0.1") as client:
            for method, path in retired:
                with self.subTest(method=method, path=path):
                    self.assertEqual(client.request(method, path, json={}).status_code, 404)
            self.assertEqual(client.get("/health/live", headers={"Host": "invalid.example"}).status_code, 400)
            response = client.get("/health/live", headers={"Origin": "http://127.0.0.1:1420"})
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertNotIn("access-control-allow-origin", response.headers)

    def test_readiness_failure_is_sanitized_and_not_cached(self):
        application=create_app('postgresql+psycopg://synthetic/absent')
        with patch.object(Database,'open',side_effect=PersistenceError()),\
             TestClient(application,base_url='http://127.0.0.1') as client:
            result=client.get('/health/ready')
            self.assertEqual(result.status_code,503)
            self.assertEqual(result.json(),{'detail':'Backend database is not ready'})
            self.assertEqual(result.headers['cache-control'],'no-store')


class DatabaseHealthTests(PostgresTestCase):
    def test_readiness_checks_head_and_releases_connections_without_mutating_data(self):
        application=self.app()
        with TestClient(application,base_url='http://127.0.0.1') as client:
            self.assertEqual(client.get('/health/ready').json(),{'status':'ready'})
            self.assertEqual(application.state.database.engine.pool.checkedout(),0)
            with self.connection() as connection:
                connection.execute(text("UPDATE alembic_version SET version_num='unreviewed'"))
            self.assertEqual(client.get('/health/ready').status_code,503)
            self.assertEqual(client.get('/health/live').status_code,200)
            self.assertEqual(application.state.database.engine.pool.checkedout(),0)
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text('SELECT count(*) FROM projects')),0)

    def test_unconfigured_store_does_not_block_database_readiness(self):
        settings = RuntimeSettings.from_environment(database_url=self.url, environment={})
        with TestClient(create_app(settings=settings), base_url="http://127.0.0.1") as client:
            self.assertEqual(client.get("/health/ready").status_code, 200)
            self.assertEqual(client.get("/health/credentials").status_code, 503)
