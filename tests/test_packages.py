"""Discover tests for the CLI and its private modules."""

import unittest
from pathlib import Path


def load_tests(_loader, tests, pattern):
    packages = Path(__file__).resolve().parents[1] / "packages"
    for directory in sorted(packages.glob("*/tests")):
        # Each component has its own discovery root.
        tests.addTests(
            unittest.TestLoader().discover(str(directory), pattern or "test*.py")
        )
    return tests
