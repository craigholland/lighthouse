"""Verify manual operator custody, abandoned-attempt recovery and transport safety."""

import contextlib
import http.client
import importlib.util
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
import urllib.request
from uuid import uuid4

spec=importlib.util.spec_from_file_location('lighthouse_bao_operator',Path(__file__).resolve().parents[1]/'docker/openbao/operator.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class OperatorTests(unittest.TestCase):
    def setUp(self):
        with patch.object(module.ssl,'create_default_context'):
            self.operator=module.Operator('https://openbao:8200','synthetic-ca','synthetic-private')

    def test_redirect_is_never_forwarded_to_another_origin_or_http(self):
        request=urllib.request.Request('https://openbao:8200/v1/sys/init',headers={'X-Vault-Token':'synthetic'})
        for target in ('http://elsewhere/path','https://elsewhere/path','https://openbao:8200/other'):
            self.assertIsNone(module._NoRedirect().redirect_request(request,None,302,'redirect',{},target))

    def test_bad_status_line_cannot_escape_as_raw_provider_text(self):
        self.operator.opener.open=Mock(side_effect=http.client.BadStatusLine('synthetic-sensitive-response'))
        with self.assertRaises(RuntimeError) as caught:self.operator.call('GET','sys/mounts')
        self.assertNotIn('synthetic-sensitive-response',str(caught.exception))

    def test_truncated_json_and_snapshot_responses_do_not_report_success(self):
        class Response(io.BytesIO):
            def getheader(self,name):return '20' if name=='Content-Length' else None
        self.operator.opener.open=Mock(return_value=Response(b'{"data":{}}'))
        with self.assertRaises(RuntimeError):self.operator.call('GET','sys/mounts')
        self.operator.require_root=Mock()
        self.operator.opener.open=Mock(return_value=Response(b'synthetic'))
        with TemporaryDirectory() as folder,contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(RuntimeError):self.operator.snapshot(str(Path(folder)/'partial'))
            self.assertNotIn('Snapshot saved',output.getvalue())

    def test_declined_custody_blocks_privileged_bootstrap_until_explicit_confirmation(self):
        self.operator.call=Mock(return_value={'root_token':'synthetic-root','keys_base64':['synthetic-share']*5})
        with patch('builtins.input',side_effect=['INITIALIZE','no']),contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(RuntimeError):self.operator.initialize(5,3)
        self.assertTrue(self.operator.custody_pending)
        self.operator.call.reset_mock()
        with self.assertRaises(RuntimeError):self.operator.bootstrap()
        self.operator.call.assert_not_called()
        with patch('builtins.input',return_value='SECURED'):self.operator.confirm_custody()
        self.assertFalse(self.operator.custody_pending)

    def test_abandoned_recovery_requires_explicit_cancel_before_new_attempt(self):
        self.operator.recovery_login=Mock()
        self.operator.call=Mock(return_value={'data':{'started':True,'progress':1,'required':3}})
        with self.assertRaises(RuntimeError):self.operator.recovery_start()
        self.operator.call.assert_called_once_with('GET','sys/generate-root-token/attempt')
        with contextlib.redirect_stdout(io.StringIO()) as output:self.operator.recovery_status()
        self.assertIn('no original OTP',output.getvalue())
        self.operator.call.reset_mock()
        with patch('builtins.input',return_value='no'):self.operator.recovery_cancel()
        self.operator.call.assert_not_called()
        with patch('builtins.input',return_value='CANCEL'),contextlib.redirect_stdout(io.StringIO()):self.operator.recovery_cancel()
        self.operator.call.assert_called_once_with('DELETE','sys/generate-root-token/attempt')

    def test_lost_start_ack_can_be_inspected_then_cancelled_by_a_fresh_console(self):
        self.operator.recovery_login=Mock()
        self.operator.call=Mock(side_effect=[{'data':{'started':False}},RuntimeError('synthetic lost acknowledgement')])
        with self.assertRaises(RuntimeError):self.operator.recovery_start()
        self.assertIsNone(self.operator.recovery)
        self.operator.call=Mock(return_value={'data':{'started':True,'progress':0,'required':3}})
        with contextlib.redirect_stdout(io.StringIO()) as output:self.operator.recovery_status()
        self.assertIn('no original OTP',output.getvalue())

    def test_relogin_preserves_in_memory_nonce_and_otp_after_operator_token_expiry(self):
        retained={'nonce':'synthetic-nonce','otp':'synthetic-otp'}
        self.operator.recovery=retained
        self.operator.call=Mock(return_value={'auth':{'client_token':'synthetic-fresh'}})
        with patch.object(module.getpass,'getpass',return_value='synthetic-password'):self.operator.recovery_login()
        self.assertIs(self.operator.recovery,retained)
        self.assertTrue(self.operator.token=='synthetic-fresh')

    def test_restore_refuses_the_ordinary_vault_origin_before_reading_backup(self):
        self.operator.require_root=Mock()
        with self.assertRaises(ValueError):self.operator.restore_snapshot('synthetic-missing-backup')

    def test_secret_id_revocation_requires_explicit_valid_accessor_and_confirmation(self):
        self.operator.require_root=Mock();self.operator.call=Mock()
        with patch('builtins.input',return_value='../invalid'):
            with self.assertRaises(ValueError):self.operator.revoke_secret_id_accessor()
        self.operator.call.assert_not_called()
        accessor=str(uuid4())
        with patch('builtins.input',side_effect=[accessor,'no']):self.operator.revoke_secret_id_accessor()
        self.operator.call.assert_not_called()
        with patch('builtins.input',side_effect=[accessor,'REVOKE']),contextlib.redirect_stdout(io.StringIO()):self.operator.revoke_secret_id_accessor()
        self.operator.call.assert_called_once_with('POST','auth/approle/role/lighthouse-backend/secret-id-accessor/destroy',{'secret_id_accessor':accessor})

    def test_emergency_auth_mount_disable_requires_root_and_explicit_confirmation(self):
        self.operator.require_root=Mock();self.operator.call=Mock()
        with patch('builtins.input',return_value='no'):self.operator.disable_approle()
        self.operator.call.assert_not_called()
        with patch('builtins.input',return_value='DISABLE'),contextlib.redirect_stdout(io.StringIO()):self.operator.disable_approle()
        self.operator.require_root.assert_called()
        self.operator.call.assert_called_once_with('DELETE','sys/auth/approle')
