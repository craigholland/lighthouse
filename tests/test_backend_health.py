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

    def test_readiness_failure_is_sanitized_and_not_cached(self):
        application=create_app('postgresql+psycopg://synthetic/absent')
        with patch.object(Database,'open',side_effect=PersistenceError()),\
             TestClient(application,base_url='http://127.0.0.1') as client:
            result=client.get('/health/ready')
            self.assertEqual(result.status_code,503)
            self.assertEqual(result.json(),{'detail':'Backend database is not ready'})
            self.assertEqual(result.headers['cache-control'],'no-store')


class DatabaseHealthTests(PostgresTestCase):
    def test_store_probe_runs_after_admission_and_before_db_but_not_metadata_or_local_status(self):
        from tests.github_fakes import Clock,Provider,Store
        store=Store();store.available=False;probes=[]
        def probe():
            self.assertEqual(application.state.database.engine.pool.checkedout(),0)
            probes.append(True)
        store.refresh_availability=probe
        settings=RuntimeSettings.from_environment(database_url=self.url,environment={
            'LIGHTHOUSE_GITHUB_APP_CLIENT_ID':'Iv-synthetic','LIGHTHOUSE_GITHUB_APP_SLUG':'synthetic'})
        with patch('src.backend.services.api.project_api.EncryptedFileCredentialStore',return_value=store),\
             patch('src.backend.services.api.project_api.GithubAuthorization',return_value=Provider(Clock())):
            application=create_app(settings=settings)
        with TestClient(application,base_url='http://127.0.0.1',headers={'Origin':'http://tauri.localhost'}) as client:
            self.assertEqual(client.get('/api/projects').status_code,200)
            self.assertEqual(client.get('/api/repo-accounts').status_code,200)
            self.assertEqual(client.get('/api/github/configuration',headers={'Host':'hostile.invalid'}).status_code,400)
            self.assertEqual(client.get('/api/github/configuration',headers={'Origin':'https://hostile.invalid'}).status_code,403)
            self.assertEqual(probes,[])
            config=client.get('/api/github/configuration').json();self.assertEqual(len(probes),1)
            headers={'X-Lighthouse-CSRF':config['csrf_token']};probes.clear()
            self.assertEqual(client.post('/api/github/authorizations',json={'extra':'invalid'},headers=headers).status_code,422)
            self.assertEqual(client.post('/api/github/authorizations',json={}).status_code,403)
            self.assertEqual(client.get('/api/github/authorizations/absent',headers=headers).status_code,410)
            self.assertEqual(client.post('/api/github/authorizations/absent/cancel',json={},headers=headers).status_code,410)
            self.assertEqual(probes,[])
            self.assertEqual(client.post('/api/github/authorizations',json={},headers=headers).status_code,409)
            self.assertEqual(len(probes),1)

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

    def test_unconfigured_store_blocks_protected_operation_before_any_provider_call(self):
        from src.backend.infrastructure.adapters.github.github_authorization import GithubAuthorization
        settings=RuntimeSettings.from_environment(database_url=self.url,environment={
            'LIGHTHOUSE_GITHUB_APP_CLIENT_ID':'Iv-public-fixture',
            'LIGHTHOUSE_GITHUB_APP_SLUG':'synthetic-lighthouse'})
        with patch.object(GithubAuthorization,'application',side_effect=AssertionError('No live provider calls')),\
             TestClient(create_app(settings=settings),base_url='http://127.0.0.1',
                        headers={'Origin':'http://tauri.localhost'}) as client:
            configuration=client.get('/api/github/configuration').json()
            self.assertTrue(configuration['configured'])
            self.assertFalse(configuration['can_start'])
            result=client.post('/api/github/authorizations',json={},
                               headers={'X-Lighthouse-CSRF':configuration['csrf_token']})
            self.assertEqual(result.status_code,409)
            self.assertEqual(result.json()['code'],'credential_store')
            self.assertEqual(client.get('/api/projects').json(),[])
            self.assertEqual(client.get('/api/repo-accounts').json(),[])
            self.assertEqual(client.get('/health/ready').status_code,200)
            self.assertEqual(client.get('/health/credentials').status_code,503)
