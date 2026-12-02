"""Verify explicit deployment settings, safe failures and native bind defaults."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.services.api.__main__ import main


_TLS = {
    key: str(Path.cwd() / "synthetic" / name)
    for key, name in (("LIGHTHOUSE_API_CERT_FILE", "cert.pem"),
                      ("LIGHTHOUSE_API_KEY_FILE", "key.pem"),
                      ("LIGHTHOUSE_OWNER_CONTROL_FILE", "owner.json"))
}


class RuntimeConfigurationTests(unittest.TestCase):
    def test_native_url_and_safe_representation_keep_loopback_default(self):
        settings=RuntimeSettings.from_environment(environment={
            'LIGHTHOUSE_DATABASE_URL':'postgresql+psycopg://fixture:synthetic-secret@localhost/lighthousedb'})
        self.assertEqual((settings.api_host,settings.api_port),('127.0.0.1',8000))
        self.assertNotIn('synthetic-secret',repr(settings))
        self.assertNotIn('database_url',repr(settings))

    def test_mounted_password_uses_structured_url_without_losing_special_characters(self):
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/'synthetic_password';file.write_text('p@ss:/#%?fixture\n')
            settings=RuntimeSettings.from_environment(environment={
                'LIGHTHOUSE_DATABASE_HOST':'db','LIGHTHOUSE_DATABASE_USER':'lighthouse_runtime',
                'LIGHTHOUSE_DATABASE_PASSWORD_FILE':str(file),'LIGHTHOUSE_API_HOST':'0.0.0.0',
                'LIGHTHOUSE_ENVIRONMENT':'deployment'})
        self.assertEqual(settings.database_url.password,'p@ss:/#%?fixture')
        self.assertEqual(settings.database_url.database,'lighthousedb')
        self.assertEqual(settings.api_host,'0.0.0.0')

    def test_invalid_or_conflicting_configuration_never_echoes_private_input(self):
        for source in (
            {},{'LIGHTHOUSE_DATABASE_URL':'invalid://synthetic-secret'},
            {'LIGHTHOUSE_DATABASE_URL':'not-a-url-with-synthetic-secret'},
            {'LIGHTHOUSE_DATABASE_URL':'postgresql+psycopg://fixture/lighthousedb',
             'LIGHTHOUSE_DATABASE_PASSWORD_FILE':'private-synthetic-secret-path'},
            {'LIGHTHOUSE_DATABASE_PASSWORD_FILE':'private-synthetic-secret-path'},
        ):
            with self.subTest(source=tuple(source)),self.assertRaises(ValueError) as caught:
                RuntimeSettings.from_environment(environment=source)
            self.assertNotIn('synthetic-secret',str(caught.exception))

    def test_empty_multiline_and_oversized_password_files_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/'synthetic_password'
            for value in ('','\n','first\nsecond','a'*4097,'a'*4096+'\nignored-suffix'):
                file.write_text(value)
                with self.subTest(length=len(value)),self.assertRaises(ValueError):
                    RuntimeSettings.from_environment(environment={
                        'LIGHTHOUSE_DATABASE_HOST':'db','LIGHTHOUSE_DATABASE_USER':'fixture',
                        'LIGHTHOUSE_DATABASE_PASSWORD_FILE':str(file)})

    def test_maximum_password_with_terminal_crlf_is_not_truncated(self):
        with tempfile.TemporaryDirectory() as directory:
            file=Path(directory)/'synthetic_password';file.write_bytes(b'a'*4096+b'\r\n')
            settings=RuntimeSettings.from_environment(environment={
                'LIGHTHOUSE_DATABASE_HOST':'db','LIGHTHOUSE_DATABASE_USER':'fixture',
                'LIGHTHOUSE_DATABASE_PASSWORD_FILE':str(file)})
        self.assertEqual(settings.database_url.password,'a'*4096)

    def test_bind_port_and_logging_settings_are_deliberate(self):
        base={'LIGHTHOUSE_DATABASE_URL':'postgresql+psycopg://fixture/lighthousedb'}
        for key,value in (('LIGHTHOUSE_API_HOST','192.0.2.1'),('LIGHTHOUSE_API_PORT','0'),
                          ('LIGHTHOUSE_API_PORT','65536'),('LIGHTHOUSE_LOG_LEVEL','verbose'),
                          ('LIGHTHOUSE_ENVIRONMENT','unknown')):
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):
                RuntimeSettings.from_environment(environment=base|{key:value})

    def test_cli_uses_one_worker_and_preserves_native_default(self):
        with patch.dict('os.environ',{'LIGHTHOUSE_DATABASE_URL':'postgresql+psycopg://fixture/lighthousedb'} | _TLS,clear=True),\
             patch('sys.argv',['lighthouse']),patch('src.backend.services.api.__main__.create_app') as factory,\
             patch('src.backend.services.api.__main__.uvicorn.run') as run:
            main()
        self.assertEqual(run.call_args.kwargs['host'],'127.0.0.1')
        self.assertEqual(run.call_args.kwargs['workers'],1)
        self.assertEqual(run.call_args.kwargs['ssl_certfile'], _TLS['LIGHTHOUSE_API_CERT_FILE'])
        self.assertFalse(run.call_args.kwargs['access_log'])
        self.assertFalse(run.call_args.kwargs['proxy_headers'])
        self.assertEqual(factory.call_args.kwargs['settings'].database_url.database,'lighthousedb')

    def test_cli_honors_explicit_container_bind_and_port(self):
        with patch.dict('os.environ',{'LIGHTHOUSE_DATABASE_URL':'postgresql+psycopg://fixture/lighthousedb',
                        'LIGHTHOUSE_API_HOST':'0.0.0.0'} | _TLS,clear=True),\
             patch('sys.argv',['lighthouse','--port','8100']),patch('src.backend.services.api.__main__.create_app'),\
             patch('src.backend.services.api.__main__.uvicorn.run') as run:
            main()
        self.assertEqual((run.call_args.kwargs['host'],run.call_args.kwargs['port']),('0.0.0.0',8100))
