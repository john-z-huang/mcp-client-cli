"""Discover workspace tests and check compatibility across packages."""

import unittest
from pathlib import Path

import mcp_client
import mcp_client_cli
import mcp_client_core


class PythonAPITests(unittest.TestCase):
    def test_existing_imports_reexport_the_core_api(self):
        for name in mcp_client_core.__all__:
            with self.subTest(name=name):
                exported = getattr(mcp_client_core, name)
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
