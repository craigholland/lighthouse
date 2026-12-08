"""Exercise disposable Node pilot setup without starting a container."""

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from tools import verify_node_pilot as pilot


class NodePilotRenderTests(unittest.TestCase):
    """Keep the rendered fixture isolated from ordinary deployment settings."""

    def test_synthetic_key_supersedes_inherited_configuration(self):
        args = SimpleNamespace(wsl=None, image="pilot:test", postgres_image="pilot-pg:test", host_loopback_only=False)
        with TemporaryDirectory() as directory, patch.dict(os.environ, {
            "LIGHTHOUSE_CREDENTIAL_KEY_FILE": "not-a-fixture-path",
            "LIGHTHOUSE_OPENBAO_IMAGE": "not-a-fixture-image",
        }), patch.object(pilot, "_port", side_effect=[49151, 49152, 49153]):
            root = Path(directory)
            fixture = pilot.Fixture(root, args)
            key = root / "credential-key"
            Fernet(key.read_bytes().strip())  # Validate only this generated fixture key; never print bytes.
            env_file = (root / "fixture.env").read_text(encoding="ascii")
            key_line = next(line for line in env_file.splitlines() if line.startswith("LIGHTHOUSE_CREDENTIAL_KEY_FILE="))
            self.assertEqual(Path(key_line.split("=", 1)[1].strip("'")), key)
            self.assertNotIn("not-a-fixture", env_file)
            self.assertNotIn("OPENBAO_", env_file)
            self.assertNotIn("LIGHTHOUSE_CREDENTIAL_KEY_FILE", fixture.environment)
            self.assertNotIn("LIGHTHOUSE_OPENBAO_IMAGE", fixture.environment)

    @unittest.skipUnless(os.getenv("LIGHTHOUSE_TEST_NODE_PILOT_WSL"), "set WSL distribution for render-only Compose")
    def test_documented_modes_render_without_container_lifecycle(self):
        wsl = os.environ["LIGHTHOUSE_TEST_NODE_PILOT_WSL"]
        for extra in ([], ["--host-loopback-only"]):
            with (
                self.subTest(flags=extra),
                patch("sys.argv", [
                    "verify_node_pilot", "--wsl", wsl, "--image", "lighthouse-dot-mvp03b:test",
                    "--postgres-image", "lighthouse-dot-mvp03b-postgres:test", "--render-only", *extra,
                ]),
                patch.object(pilot.Fixture, "compose", side_effect=AssertionError("not a render command")),
                patch.object(pilot.Fixture, "cleanup", side_effect=AssertionError("render must not clean up containers")),
                redirect_stdout(StringIO()) as output,
            ):
                pilot.main()
                self.assertIn("Approved ingress renders", output.getvalue())
