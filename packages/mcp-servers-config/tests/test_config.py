from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_client_cli._servers_config.registry_file import (
    ConfigError,
    RegisteredServer,
    ServerConfig,
    edit_registry,
    read_registry,
)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.path = self.root / "mcp-servers.json"

    def test_default_registry_is_lazy_and_uses_xdg(self):
        path = self.root / "mcp-client-cli" / "mcp-servers.json"
        with patch.dict(os.environ, XDG_CONFIG_HOME=str(self.root)):
            self.assertEqual(read_registry().servers, {})
            self.assertFalse(path.exists())
            with edit_registry() as data:
                data.default_pass_env = ["HTTP_PROXY"]
            self.assertEqual(read_registry(str(path)).default_pass_env, ["HTTP_PROXY"])

    def test_launch_defaults_stay_out_of_the_saved_configuration(self):
        with edit_registry(self.path) as data:
            data.default_pass_env = ["HTTP_PROXY"]
            data.servers["local"] = RegisteredServer(
                identity="fixture",
                config=ServerConfig(command=sys.executable, pass_env=["TOKEN"]),
            )
        snapshot = read_registry(self.path)
        config = snapshot.servers["local"].config
        self.assertEqual(snapshot.for_launch(config).pass_env, ["HTTP_PROXY", "TOKEN"])
        self.assertEqual(config.pass_env, ["TOKEN"])
        config.no_default_pass_env = True
        self.assertEqual(snapshot.for_launch(config).pass_env, ["TOKEN"])

    def test_aborted_edit_keeps_the_original_file(self):
        original = b'{"default_pass_env":["HTTP_PROXY"]}'
        self.path.write_bytes(original)
        with self.assertRaises(RuntimeError):
            with edit_registry(self.path) as data:
                data.default_pass_env.clear()
                raise RuntimeError("cancel edit")
        self.assertEqual(self.path.read_bytes(), original)

    def test_invalid_edit_cannot_persist_or_expose_an_assignment(self):
        self.path.write_text("{}")
        with self.assertRaises(ConfigError) as failure:
            with edit_registry(self.path) as data:
                data.default_pass_env.append("TOKEN=private-value")
        self.assertNotIn("private-value", str(failure.exception))
        self.assertEqual(self.path.read_text(), "{}")
