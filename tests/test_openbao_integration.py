"""Exercise actual disposable TLS OpenBao and PostgreSQL using synthetic pairs only."""

from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import os
import socket
import threading
import time
import unittest
from uuid import uuid4
from urllib.parse import urlsplit

from sqlalchemy import text

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.errors.persistence import PersistenceError
from src.backend.domain.github.authorization import GithubTokens
from src.backend.infrastructure.adapters.github.openbao_credentials import OpenBaoCredentialStore
from src.backend.infrastructure.configuration import OpenBaoSettings
from src.backend.services.account_authorization import AccountAuthorizationService
from src.backend.services.github_authorization import GithubAuthorizationService
from src.backend.services.models.repository import ProjectRegistration
from src.backend.services.project_registration import ProjectRegistrationService
from src.backend.services.repo_account_registration import RepoAccountRegistrationService
from src.backend.services.repository_discovery import RepositoryDiscoveryService
from tests.github_fakes import Clock, Provider, Timer
from tests.postgres_fixtures import PostgresTestCase


def disposable_settings():
    """Select only explicitly named test-vault configuration, never ordinary app settings."""
    names=('ADDRESS','CA_FILE','ROLE_ID_FILE','SECRET_ID_FILE')
    values=[os.getenv('LIGHTHOUSE_TEST_OPENBAO_'+name,'') for name in names]
    if not all(values): raise unittest.SkipTest('Configure a disposable TLS OpenBao test vault')
    return OpenBaoSettings(*values)


class OpenBaoIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.settings=disposable_settings();self.store=OpenBaoCredentialStore(self.settings)
        self.store.refresh_availability();self.assertTrue(self.store.available)
        self.keys=[]
        self.addCleanup(self.cleanup)

    def cleanup(self):
        for key in self.keys:self.store.delete(key)

    def test_real_contract_replacement_absence_and_permanent_delete(self):
        key=str(uuid4());self.keys.append(key)
        value=GithubTokens('synthetic-access-'+uuid4().hex,'synthetic-refresh-'+uuid4().hex,2000000000.125,2000200000)
        self.assertIsNone(self.store.get(key));self.store.put(key,value)
        self.assertTrue(self.store.get(key)==value)
        changed=replace(value,access_token='synthetic-changed')
        self.store.put(key,changed);self.assertTrue(self.store.get(key)==changed)
        self.store.delete(key);self.store.delete(key);self.assertIsNone(self.store.get(key))

    def test_application_policy_denies_enumeration_administration_and_unrelated_paths(self):
        lease=self.store._lease
        for method,path in (('LIST','lighthouse/metadata/github'),('GET','sys/policies/acl'),
                            ('POST','sys/mounts/unrelated'),('GET','lighthouse/data/agents/'+str(uuid4())),
                            ('GET','auth/approle/role/lighthouse-backend'),('GET','lighthouse/metadata/github/'+str(uuid4()))):
            reply=self.store._http.request(method,path,deadline=time.monotonic()+3,token=lease.token,
                data={} if method=='POST' else None)
            self.assertEqual(reply.status,403)

    def test_real_renewal_and_reauthentication_use_restricted_tokens(self):
        original=self.store._lease
        self.store._lease=replace(original,renew_at=0)
        self.assertIsNone(self.store.get(str(uuid4())))
        self.assertTrue(self.store._lease.token==original.token)
        self.store._lease=replace(self.store._lease,expires=0,renew_at=0)
        self.assertIsNone(self.store.get(str(uuid4())))
        self.assertFalse(self.store._lease.token==original.token)

    def test_invalid_secret_id_and_wrong_ca_are_fail_closed(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            invalid=Path(folder)/'synthetic-invalid';invalid.write_text('synthetic-invalid')
            for settings in (replace(self.settings,secret_id_file=str(invalid)),
                             replace(self.settings,ca_certificate_file=str(invalid)),
                             replace(self.settings,address='http://openbao:8200')):
                store=OpenBaoCredentialStore(settings);store.refresh_availability()
                self.assertFalse(store.available)
                with self.assertRaises(CredentialError):store.get(str(uuid4()))

    def test_actual_tls_hostname_verification_and_unavailable_listener(self):
        address=urlsplit(self.settings.address)
        ip=socket.gethostbyname(address.hostname)
        for origin in (f'https://{ip}:{address.port or 8200}', f'https://{address.hostname}:1'):
            store=OpenBaoCredentialStore(replace(self.settings,address=origin))
            store.refresh_availability();self.assertFalse(store.available)
            with self.assertRaises(CredentialError):store.get(str(uuid4()))

    def test_competing_real_readers_share_one_approle_login(self):
        store=OpenBaoCredentialStore(self.settings);original=store._http.request
        calls=[];lock=threading.Lock()
        def observed(method,path,**kwargs):
            with lock:calls.append(path)
            return original(method,path,**kwargs)
        store._http.request=observed
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=tuple(pool.map(lambda _:store.get(str(uuid4())),range(8)))
        self.assertTrue(all(value is None for value in results))
        self.assertEqual(calls.count('auth/approle/login'),1)

    def test_real_write_and_delete_with_lost_acknowledgements_are_not_replayed(self):
        key=str(uuid4());self.keys.append(key)
        pair=GithubTokens('synthetic-lost-access','synthetic-lost-refresh',2000000000.25,2001000000)
        original=self.store._http.request;mutations=[]
        def lost(method,path,**kwargs):
            result=original(method,path,**kwargs)
            if (method=='POST' and '/data/' in path) or method=='DELETE':
                mutations.append(method)
                raise CredentialError('Synthetic lost acknowledgement after real mutation')
            return result
        self.store._http.request=lost
        with self.assertRaises(CredentialError):self.store.put(key,pair)
        self.assertTrue(self.store.get(key)==pair)
        with self.assertRaises(CredentialError):self.store.delete(key)
        self.assertIsNone(self.store.get(key))
        self.assertEqual(mutations,['POST','DELETE'])
        self.store._http.request=original


class OpenBaoPostgresWorkflowTests(PostgresTestCase):
    def setUp(self):
        self.vault_settings=disposable_settings()
        super().setUp()
        self.store=OpenBaoCredentialStore(self.vault_settings)
        self.references=[];self.addCleanup(self.cleanup_pairs)
        original=self.store._http.request
        def guarded(*args,**kwargs):
            self.assertEqual(self.database.engine.pool.checkedout(),0,'OpenBao request held a PG connection')
            return original(*args,**kwargs)
        self.store._http.request=guarded
        self.store.refresh_availability();self.assertTrue(self.store.available)
        original_put=self.store.put
        def retain(key,value):self.references.append(key);return original_put(key,value)
        self.store.put=retain
        self.clock=Clock();self.provider=Provider(self.clock)
        self.auth=GithubAuthorizationService(self.provider,self.store,now=self.clock,timer_factory=Timer)
        self.registration=RepoAccountRegistrationService(self.auth,self.store,now=self.clock)
        self.access=AccountAuthorizationService(self.provider,self.store,now=self.clock)
        self.discovery=RepositoryDiscoveryService(self.access,self.provider,monotonic=self.clock)

    def cleanup_pairs(self):
        for key in self.references:self.store.delete(key)

    def register(self):
        attempt=self.auth.start()['attempt_id'];self.clock.advance(5)
        self.assertEqual(self.auth.poll(attempt)['status'],'authorized')
        candidate=self.auth.candidates(attempt)[0][0]
        return self.registration.register(attempt,candidate,'Synthetic',self.accounts,self.resources.bindings,
            transactions=self.resources.transactions)

    def binding(self,uid):
        with self.resources.transactions.transaction():return self.resources.bindings.get(uid)

    def test_registration_refresh_reconnection_and_project_use_real_vault_without_pg_connections_during_io(self):
        saved=self.register();original=self.binding(saved.account.uid)
        self.assertTrue(self.store.get(original.credential_key)==self.provider.tokens)
        self.clock.advance(28801)
        self.assertEqual(self.access.check(saved.account.uid,self.accounts,self.resources.bindings,
            transactions=self.resources.transactions)['state'],'completed')
        refreshed=self.binding(saved.account.uid)
        self.assertEqual(refreshed.credential_key,original.credential_key)
        self.assertFalse(self.store.get(refreshed.credential_key).access_token==self.provider.tokens.access_token)
        self.provider.tokens=replace(self.provider.tokens,expires_at=self.clock()+28800)
        reconnected=self.register();current=self.binding(saved.account.uid)
        self.assertEqual(reconnected.account.uid,saved.account.uid)
        self.assertEqual(current.uid,original.uid)
        self.assertIsNone(self.store.get(refreshed.credential_key))
        registration=ProjectRegistrationService(self.discovery,self.access)
        project=registration.register(ProjectRegistration(repo_account_uid=saved.account.uid,
            github_repository_id=101,name='Synthetic Project',description=''),self.accounts,self.resources.bindings,
            self.projects,transactions=self.resources.transactions)
        self.assertEqual(self.projects.get(project.uid),project)

    def test_failed_atomic_binding_commit_compensates_real_vault_write(self):
        with self.connection() as connection:
            connection.exec_driver_sql("CREATE FUNCTION reject_binding() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'synthetic binding failure'; END $$")
            connection.exec_driver_sql('CREATE TRIGGER reject_binding BEFORE INSERT ON repo_account_authorizations FOR EACH ROW EXECUTE FUNCTION reject_binding()')
        with self.assertRaises(PersistenceError):self.register()
        self.assertEqual(self.accounts.list(),())
        self.assertEqual(len(self.references),1)
        self.assertIsNone(self.store.get(self.references[0]))
        with self.connection() as connection:
            self.assertEqual(connection.scalar(text('SELECT count(*) FROM repo_account_authorizations')),0)
