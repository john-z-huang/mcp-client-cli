"""Carry the source commit through sdist, wheel and editable builds."""

from __future__ import annotations

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


def _git_commit(root: Path) -> str:
    # A wheel built from an sdist must keep the original checkout's revision.
    source = root / "GIT_COMMIT"
    if source.is_file():
        return source.read_text(encoding="ascii").strip()
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=root,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


class CustomBuildHook(BuildHookInterface):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        self._temp = TemporaryDirectory()
        stamp = Path(self._temp.name) / "GIT_COMMIT"
        stamp.write_text(_git_commit(Path(self.root)) + "\n", encoding="ascii")
        key = "force_include" if self.target_name == "sdist" else "extra_metadata"
        build_data[key][str(stamp)] = stamp.name

    def finalize(
        self, version: str, build_data: dict[str, Any], artifact_path: str
    ) -> None:
        self._temp.cleanup()
