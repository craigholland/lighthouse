"""Verify bounded GitHub-specific retention and authentication failure semantics."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import io
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.backend.domain.errors.github import CredentialError
from src.backend.domain.github.authorization import GithubTokens
from src.backend.infrastructure.adapters.github._openbao_http import _Reply, _DeadlineReader, _OpenBaoHttp
from src.backend.infrastructure.adapters.github.openbao_credentials import OpenBaoCredentialStore
from src.backend.infrastructure.configuration import OpenBaoSettings


class HttpFixture:
    def __init__(self):
        self.calls, self.entries = [], {}
        self.overrides = {}
        self.logins = 0
        self.before = None

    def request(self, method, path, *, deadline, token="", data=None):
        self.calls.append((method, path))
        if self.before: self.before(method, path)
        if path in self.overrides:
            result = self.overrides[path]
            if isinstance(result, Exception): raise result
            return result
        if path == 'sys/health': return _Reply(200, {'initialized':True,'sealed':False})
        if path in ('auth/approle/login','auth/token/renew-self'):
            if path.endswith('login'): self.logins += 1
            return _Reply(200, {'auth':{'client_token':'synthetic-application-token',
                'policies':['lighthouse-github'],'renewable':True,'lease_duration':900}})
        key=path.rsplit('/',1)[-1]
        if method=='POST':
            self.entries[key]=data['data']
            return _Reply(200, {'data':{'version':1,'created_time':'2026-11-30T00:00:00Z'}})
        if method=='DELETE': self.entries.pop(key,None); return _Reply(204,None)
        if key not in self.entries: return _Reply(404,{'errors':[]})
        return _Reply(200,{'data':{'data':self.entries[key], 'metadata':{'destroyed':False,'deletion_time':''}}})


class OpenBaoCredentialTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)
        for name in ('role','secret'): (self.path/name).write_text('synthetic-'+name)
        self.settings=OpenBaoSettings('https://openbao:8200','synthetic-ca',str(self.path/'role'),str(self.path/'secret'))
        self.store=OpenBaoCredentialStore(self.settings)
        self.http=HttpFixture();self.store._http=self.http
        self.key=str(uuid4())
        self.tokens=GithubTokens('synthetic-access','synthetic-refresh',2000000000.125,2000100000)

    def test_construction_and_property_perform_no_io_and_unconfigured_fails_closed(self):
        with patch.object(_OpenBaoHttp,'request',side_effect=AssertionError('No I/O')):
            store=OpenBaoCredentialStore(OpenBaoSettings())
            self.assertFalse(store.available);store.refresh_availability();self.assertFalse(store.available)
            with self.assertRaises(CredentialError): store.get(self.key)
        self.assertEqual(self.http.calls,[])

    def test_origin_requires_verified_https_and_no_credentials_or_routes(self):
        for value in ('http://openbao','https://user:secret@openbao','https://openbao/path','https://openbao?query=secret','https://openbao/#fragment'):
            with self.subTest(origin=value),self.assertRaises(ValueError): _OpenBaoHttp(value,'synthetic-ca')

    def test_invalid_reference_fails_before_auth_or_network_for_every_operation(self):
        for value in ('../../other',str(uuid4()).upper(),'',None,uuid4()):
            for operation in (lambda:self.store.get(value),lambda:self.store.put(value,self.tokens),lambda:self.store.delete(value)):
                with self.assertRaises(CredentialError): operation()
        self.assertEqual(self.http.calls,[])

    def test_roundtrip_replacement_and_permanent_idempotent_cleanup_preserve_expiries(self):
        self.assertIsNone(self.store.get(self.key))
        self.store.put(self.key,self.tokens)
        self.assertTrue(self.store.get(self.key)==self.tokens)
        updated=replace(self.tokens,access_token='synthetic-replacement')
        self.store.put(self.key,updated);self.assertTrue(self.store.get(self.key)==updated)
        self.store.delete(self.key);self.store.delete(self.key)
        self.assertIsNone(self.store.get(self.key))
        self.assertIn(('DELETE','lighthouse/metadata/github/'+self.key),self.http.calls)

    def test_available_is_cached_authenticated_hint_without_reading_any_entry(self):
        self.store.refresh_availability();self.assertTrue(self.store.available)
        calls=len(self.http.calls)
        for _ in range(10): self.assertTrue(self.store.available);self.store.refresh_availability()
        self.assertEqual(len(self.http.calls),calls)
        self.assertFalse(any('/data/' in path for _,path in self.http.calls))

    def test_sealed_or_invalid_health_cannot_claim_ready(self):
        for response in (_Reply(503,{'sealed':True}),_Reply(200,{'initialized':True}),_Reply(200,{'initialized':False,'sealed':False}),CredentialError('fixture unavailable')):
            self.http.overrides['sys/health']=response;self.store._probe_after=0
            self.store.refresh_availability();self.assertFalse(self.store.available)
        self.assertEqual(self.http.logins,0)

    def test_only_verified_absent_shape_is_none(self):
        path='lighthouse/data/github/'+self.key
        for reply in (_Reply(404,{'errors':['wrong mount']}),_Reply(404,None),_Reply(404,{'errors':[],'data':None}),_Reply(200,{}),_Reply(302,None)):
            self.http.overrides[path]=reply
            with self.assertRaises(CredentialError): self.store.get(self.key)

    def test_malformed_token_schema_rejects_extra_fields_nulls_wrong_types_and_nonfinite_expiry(self):
        self.store.put(self.key,self.tokens)
        valid=dict(self.http.entries[self.key])
        for changes in ({'access_token':''},{'refresh_token':None},{'expires_at':True},{'expires_at':10**500},{'expires_at':float('nan')},{'expires_at':float('inf')},{'refresh_expires_at':0},{'unrelated':'value'}):
            self.http.entries[self.key]=valid|changes
            with self.assertRaises(CredentialError): self.store.get(self.key)
        self.http.entries[self.key]={'access_token':'synthetic'}
        with self.assertRaises(CredentialError): self.store.get(self.key)

    def test_invalid_write_acknowledgement_does_not_confirm_retention(self):
        self.http.overrides['lighthouse/data/github/'+self.key]=_Reply(200,{'data':{'version':True,'created_time':''}})
        with self.assertRaises(CredentialError): self.store.put(self.key,self.tokens)
        self.assertEqual(sum(method=='POST' and '/data/' in path for method,path in self.http.calls),1)

    def test_lost_write_ack_is_not_replayed_and_explicit_readback_can_recover(self):
        original=self.http.request
        def lost(method,path,**kwargs):
            reply=original(method,path,**kwargs)
            if method=='POST' and '/data/' in path: raise CredentialError('synthetic lost acknowledgement')
            return reply
        self.http.request=lost
        with self.assertRaises(CredentialError): self.store.put(self.key,self.tokens)
        self.assertEqual(sum('/data/' in path and method=='POST' for method,path in self.http.calls),1)
        self.assertTrue(self.store.get(self.key)==self.tokens)

    def test_failed_delete_remains_uncertain_and_recovery_is_explicit(self):
        self.store.put(self.key,self.tokens)
        path='lighthouse/metadata/github/'+self.key
        self.http.overrides[path]=_Reply(503,{'errors':['synthetic-only']})
        with self.assertRaises(CredentialError): self.store.delete(self.key)
        self.assertTrue(self.store.get(self.key)==self.tokens)
        del self.http.overrides[path]
        self.store.delete(self.key);self.assertIsNone(self.store.get(self.key))

    def test_operational_http_errors_and_exception_messages_are_sanitized(self):
        path='lighthouse/data/github/'+self.key
        for status in (400,401,403,429,500,502,503):
            self.http.overrides[path]=_Reply(status,{'errors':['synthetic-sensitive-response']})
            with self.assertRaises(CredentialError) as caught: self.store.get(self.key)
            self.assertNotIn('synthetic-sensitive-response',str(caught.exception))

    def test_login_requires_short_renewable_exact_policy_without_root_or_default(self):
        valid=self.http.request('POST','auth/approle/login',deadline=time.monotonic()+3).value['auth']
        for changes in ({'policies':['root']},{'policies':['default','lighthouse-github']},{'renewable':False},{'lease_duration':True},{'lease_duration':3601},{'client_token':'synthetic\ninvalid'}):
            self.store._lease=None
            self.http.overrides['auth/approle/login']=_Reply(200,{'auth':valid|changes})
            with self.assertRaises(CredentialError): self.store.get(self.key)

    def test_missing_and_oversize_identity_fail_without_secret_in_errors(self):
        for value in ('','synthetic\nsecret','x'*4097):
            (self.path/'secret').write_text(value)
            with self.assertRaises(CredentialError) as caught: self.store.get(self.key)
            self.assertNotIn('synthetic',str(caught.exception))
        (self.path/'secret').unlink()
        with self.assertRaises(CredentialError): self.store.get(self.key)
        self.assertEqual(self.http.calls,[])

    def test_renewal_then_reauthentication_when_renewal_is_denied(self):
        self.store.get(self.key)
        self.store._lease=replace(self.store._lease,renew_at=time.monotonic()-1)
        self.store.get(self.key)
        self.assertIn(('POST','auth/token/renew-self'),self.http.calls)
        self.assertEqual(self.http.logins,1)
        self.store._lease=replace(self.store._lease,renew_at=time.monotonic()-1)
        self.http.overrides['auth/token/renew-self']=_Reply(403,{'errors':['denied']})
        self.store.get(self.key);self.assertEqual(self.http.logins,2)

    def test_expired_lease_reauthenticates_without_attempting_renewal(self):
        self.store.get(self.key)
        self.store._lease=replace(self.store._lease,expires=time.monotonic()-1,renew_at=0)
        self.assertFalse(self.store.available)
        self.store.get(self.key);self.assertEqual(self.http.logins,2)
        self.assertNotIn(('POST','auth/token/renew-self'),self.http.calls)

    def test_competing_callers_share_one_login_without_blocking_property(self):
        started,release=threading.Event(),threading.Event()
        def pause(method,path):
            if path=='auth/approle/login': started.set();self.assertTrue(release.wait(2))
        self.http.before=pause
        with ThreadPoolExecutor(max_workers=5) as pool:
            first=pool.submit(self.store.get,self.key);self.assertTrue(started.wait(2))
            others=[pool.submit(self.store.get,self.key) for _ in range(3)]
            self.assertFalse(self.store.available)
            release.set();self.assertIsNone(first.result(2))
            for other in others:self.assertIsNone(other.result(2))
        self.assertEqual(self.http.logins,1)

    def test_simultaneous_availability_probes_have_one_in_flight_health_exchange(self):
        started,release=threading.Event(),threading.Event()
        def pause(method,path):
            if path=='sys/health':started.set();self.assertTrue(release.wait(2))
        self.http.before=pause
        with ThreadPoolExecutor(max_workers=8) as pool:
            first=pool.submit(self.store.refresh_availability);self.assertTrue(started.wait(2))
            others=[pool.submit(self.store.refresh_availability) for _ in range(7)]
            for other in others:other.result(1)
            release.set();first.result(2)
        self.assertEqual(self.http.calls.count(('GET','sys/health')),1)
        self.assertTrue(self.store.available)

    def test_authentication_lock_wait_uses_remaining_deadline(self):
        self.store._auth_lock.acquire()
        try:
            started=time.monotonic()
            with self.assertRaises(CredentialError): self.store._authenticate(started+0.02)
            self.assertLess(time.monotonic()-started,0.5)
        finally:self.store._auth_lock.release()

    def test_deadline_reader_bounds_slow_stream_and_total_received_bytes(self):
        class Connection:
            def settimeout(self,timeout):self.timeout=timeout
            def recv_into(self,buffer):buffer[:1]=b'x';return 1
        connection=Connection();reader=_DeadlineReader(connection,time.monotonic()+1)
        self.assertEqual(reader.readinto(bytearray(10)),1)
        reader.deadline=time.monotonic()-1
        with self.assertRaises(TimeoutError):reader.readinto(bytearray(10))
        reader.deadline=time.monotonic()+1;reader.received=131073
        with self.assertRaises(TimeoutError):reader.readinto(bytearray(10))

    def test_transport_failure_is_static_and_does_not_echo_private_path(self):
        client=_OpenBaoHttp('https://openbao','synthetic-secret-private-path')
        with self.assertRaises(CredentialError) as caught:client.request('GET','sys/health',deadline=time.monotonic()+1)
        self.assertNotIn('synthetic',str(caught.exception))

    def test_http_parser_rejects_truncated_oversize_invalid_and_ambiguous_replies_without_replay(self):
        ca=self.path/'ca';ca.write_text('synthetic-ca')
        class Connection:
            def __init__(self,payload):self.payload=io.BytesIO(payload);self.sends=0
            def settimeout(self,timeout):pass
            def sendall(self,payload):self.sends+=1
            def recv_into(self,buffer):return self.payload.readinto(buffer)
            def close(self):self.payload.close()
        success=b'{"data":{"version":1,"created_time":"synthetic"}}'
        cases=[b'HTTP/1.1 200 OK\r\nContent-Length: '+str(len(success)+1).encode()+b'\r\n\r\n'+success,
               b'HTTP/1.1 200 OK\r\nContent-Length: 65537\r\n\r\n',
               b'HTTP/1.1 200 OK\r\nContent-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n{}',
               b'HTTP/1.1 200 OK\r\nContent-Length: 13\r\n\r\n{"x":1,"x":2}',
               b'HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nNaN',
               b'HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n30\r\n'+success]
        for payload in cases:
            connection=Connection(payload)
            with patch('src.backend.infrastructure.adapters.github._openbao_http.socket.create_connection',return_value=connection),\
                 patch('src.backend.infrastructure.adapters.github._openbao_http.ssl.SSLContext') as context:
                context.return_value.wrap_socket.return_value=connection
                client=_OpenBaoHttp('https://openbao',str(ca))
                with self.assertRaises(CredentialError):client.request('POST','lighthouse/data/github/'+self.key,deadline=time.monotonic()+1,data={})
            self.assertEqual(connection.sends,1)
