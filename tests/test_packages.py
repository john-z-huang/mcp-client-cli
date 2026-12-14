"""Discover workspace tests and check compatibility across packages."""

import tomllib
import unittest
from pathlib import Path

import mcp_client
import mcp_client_cli
import mcp_client_protocol_impl
import mcp_client_protocol_wrap


class WorkspaceTests(unittest.TestCase):
    def test_direct_workspace_dependencies(self):
        root = Path(__file__).resolve().parents[1]
        lock = tomllib.loads((root / "uv.lock").read_text())
        members = set(lock["manifest"]["members"])
        dependencies = {
            pkg["name"]: {dep["name"] for dep in pkg.get("dependencies", [])} & members
            for pkg in lock["package"]
            if pkg["name"] in members
        }
        impl = "mcp-client-protocol-impl"
        wrap = "mcp-client-protocol-wrap"
        config = "mcp-servers-config"
        self.assertEqual(
            dependencies,
            {
                "mcp-client-cli": {impl, wrap},
                wrap: {impl, config},
                impl: set(),
                config: set(),
            },
        )


class PythonAPITests(unittest.TestCase):
    def test_existing_imports_reexport_the_client_api(self):
        self.assertIs(
            mcp_client_protocol_impl.ClientError, mcp_client_protocol_wrap.ClientError
        )
        for name in mcp_client_protocol_wrap.__all__:
            with self.subTest(name=name):
                exported = getattr(mcp_client_protocol_wrap, name)
                self.assertIs(getattr(mcp_client_cli, name), exported)
                self.assertIs(getattr(mcp_client, name), exported)


def load_tests(_loader, tests, pattern):
    packages = Path(__file__).resolve().parents[1] / "packages"
    for directory in sorted(packages.glob("*/tests")):
        # Each component has its own discovery root.
        tests.addTests(
            unittest.TestLoader().discover(str(directory), pattern or "test*.py")
        )
    return tests
