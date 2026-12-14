from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_client_protocol_wrap import ClientError, Registry, ServerConfig


class RegistryFileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.path = self.root / "servers.json"

    def test_missing_file_is_empty_but_invalid_files_are_not_overwritten(self):
        registry = Registry(self.path)
        self.assertEqual(registry.list(), [])
        self.assertFalse(self.path.exists())

        for invalid in (b"{", b'{"version":2}', b'{"servers":{"broken":{}}}'):
            with self.subTest(invalid=invalid):
                self.path.write_bytes(invalid)
                with self.assertRaises(ClientError) as failure:
                    registry.add("local", ServerConfig(command=sys.executable))
                self.assertEqual(failure.exception.code, "registry_error")
                self.assertEqual(self.path.read_bytes(), invalid)

    def test_registry_uses_project_directory_and_respects_overrides(self):
        relative = Path("mcp-client-cli/mcp-servers.json")
        with patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=""):
            Registry().add("local", ServerConfig(command=sys.executable))
            self.assertEqual(
                Registry(self.root / ".config" / relative).list(), ["local"]
            )
            os.environ["XDG_CONFIG_HOME"] = str(self.root / "xdg")
            self.assertEqual(Registry().path, self.root / "xdg" / relative)
            self.assertEqual(Registry(self.path).path, self.path)

    def test_registry_omits_defaults_on_add_update_and_remove(self):
        registry = Registry(self.path)
        minimal = {"command": sys.executable}
        defaults = ServerConfig(command=sys.executable, mode="auto", args=[], cwd=None)
        added = registry.add("local", defaults)
        saved = json.loads(registry.path.read_text())
        self.assertEqual(saved["servers"]["local"]["config"], minimal)
        self.assertNotIn("default_pass_env", saved)

        custom = ServerConfig(
            command=sys.executable, mode="legacy", no_default_pass_env=True
        )
        registry.update("local", custom)
        expected = {
            "identity": added.identity,
            "config": {**minimal, "mode": "legacy", "no_default_pass_env": True},
        }
        self.assertEqual(
            json.loads(registry.path.read_text())["servers"]["local"], expected
        )
        self.assertEqual(registry.get("local").config, custom)

        # Removing another server also compacts untouched entries from older files.
        registry.add("temporary", defaults)
        saved = json.loads(registry.path.read_text())
        saved["servers"]["local"]["config"] = custom.model_dump(mode="json")
        saved["default_pass_env"] = ["HTTP_PROXY"]
        registry.path.write_text(json.dumps(saved))
        registry.remove("temporary")
        self.assertEqual(
            json.loads(registry.path.read_text())["servers"], {"local": expected}
        )
        registry.remove("local")
        self.assertEqual(
            json.loads(registry.path.read_text()),
            {
                "version": 1,
                "default_pass_env": ["HTTP_PROXY"],
                "servers": {},
            },
        )
