"""Assert Pass 3 composition does not leak the Owner routes or database lifecycle."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch, sentinel

from src.backend.domain.errors.runtime_proof import RuntimeProofError
from src.backend.infrastructure.configuration import RuntimeSettings
from src.backend.services.api import runtime_startup


class RuntimeStartupTests(unittest.TestCase):
    """Keep listener identities, route graphs and shutdown ownership disjoint."""

    def setUp(self):
        """Supply synthetic absolute paths and leave every external dependency untouched."""
        directory = self.enterContext(TemporaryDirectory())
        root = Path(directory)
        self.ca = root / "machine.pem"
        self.proxy = root / "caddy.pem"
        self.settings = RuntimeSettings.from_environment(
            database_url="postgresql+psycopg://fixture/fixture",
            environment={
                "LIGHTHOUSE_API_CERT_FILE": str(root / "backend.pem"),
                "LIGHTHOUSE_API_KEY_FILE": str(root / "backend.key"),
                "LIGHTHOUSE_OWNER_CONTROL_FILE": str(root / "control.json"),
            },
        )

    def _build(self, *, origin="https://fixture.invalid:8443", machine_ca=None):
        """Build only the test composition; mock every file and storage adapter."""
        return runtime_startup.build_runtime_pair(
            self.settings, origin=origin, machine_ca_path=machine_ca or self.ca,
            proxy_leaf_path=self.proxy,
        )

    @patch.object(runtime_startup, "create_app")
    def test_invalid_inputs_fail_before_composition(self, create):
        """Reject noncanonical origins and relative CA paths before application setup."""
        for origin in ("http://fixture.invalid", "https://fixture.invalid/path"):
            with self.subTest(origin=origin), self.assertRaises(RuntimeProofError):
                self._build(origin=origin)
        with self.assertRaises(ValueError):
            self._build(machine_ca=Path("relative.pem"))
        create.assert_not_called()

    def test_pair_uses_distinct_apps_trust_and_only_one_database(self):
        """Attach Owner mutations only to 8000 and share one once-owned database."""
        with TemporaryDirectory() as directory:
            ca = Path(directory) / "machine.pem"
            ca.write_bytes(b"public fixture")
            with (
                patch.object(runtime_startup, "create_app") as create,
                patch.object(runtime_startup, "owner_server_tls", return_value=sentinel.owner_tls),
                patch.object(runtime_startup, "proxy_server_tls", return_value=sentinel.runtime_tls) as tls,
                patch.object(runtime_startup, "configure_owner_api") as configure,
                patch.object(runtime_startup, "RuntimeOwnerHttp") as owner_routes,
                patch.object(runtime_startup, "create_runtime_app", return_value=sentinel.runtime) as runtime,
                patch.object(runtime_startup, "ListenerPair") as listen,
            ):
                pair = self._build(machine_ca=ca)
                app = create.return_value
                db = app.state.database
                self.assertIs(pair, listen.return_value)
                self.assertEqual(tls.call_args.args[-1], self.proxy)
                owner, internal = listen.call_args.args
                self.assertEqual((owner.app, owner.port, owner.tls), (app, 8000, sentinel.owner_tls))
                self.assertEqual((internal.app, internal.port, internal.tls),
                                 (sentinel.runtime, 8001, sentinel.runtime_tls))
                configure.assert_called_once_with(app, Path(self.settings.owner_control_file))
                owner_routes.return_value.configure.assert_called_once_with(app)
                owner_routes.assert_called_once_with(db, runtime.call_args.args[1], b"public fixture")
                self.assertEqual(runtime.call_args.args[::2], (db, "https://fixture.invalid:8443"))
                db.dispose.assert_not_called()
                listen.call_args.kwargs["dispose"]()
                db.dispose.assert_called_once_with()
