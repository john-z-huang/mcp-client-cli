from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "scripts" / "setup-codex-mcp-client.py"


@unittest.skipUnless(Path("/bin/bash").is_file(), "requires Bash")
class ClientSetupTests(unittest.TestCase):
    def test_codex_client_setup_installs_from_source_and_verifies_the_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="codex client setup ") as directory:
            root = Path(directory).resolve()
            bin_dir = root / "tool bin"
            bin_dir.mkdir()
            log = root / "calls"
            uv = root / "uv"
            uv.write_text(
                "#!/bin/bash\n"
                'printf "%s\\0" "$@" >> "$CALL_LOG"\n'
                'case "$1 $2" in\n'
                '    "tool install") exit "$INSTALL_STATUS" ;;\n'
                '    "tool dir") printf "%s\\n" "$TOOL_BIN" ;;\n'
                "    *) exit 19 ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            cli = bin_dir / "dev_agent_toolkit_mcp_client_cli"
            cli.write_text(
                '#!/bin/bash\nprintf "%s\\0" "${0##*/}" "$@" >> "$CALL_LOG"\n'
                'printf "usage: %s [-h]\\n" "${0##*/}"\n',
                encoding="utf-8",
            )
            for path in (uv, cli):
                path.chmod(0o755)
            codex_home = root / "codex"
            env = {
                **os.environ,
                "PATH": f"{root}:/usr/bin:/bin",
                "TOOL_BIN": str(bin_dir),
                "CALL_LOG": str(log),
                "CODEX_HOME": str(codex_home),
            }
            source = str(ROOT)
            install = ["tool", "install", "--managed-python"]
            package = ["--reinstall-package", "dev-agent-toolkit-mcp-client", source]
            verify = ["tool", "dir", "--bin", cli.name, "--help"]
            for options, install_status, status, expected in (
                (["--help"], 0, 0, []),
                (["--dry-run"], 0, 0, []),
                ([], 0, 0, [*install, *package, *verify]),
                (["--force"], 0, 0, [*install, "--force", *package, *verify]),
                ([], 23, 1, [*install, *package]),
            ):
                with self.subTest(options=options, install_status=install_status):
                    log.write_bytes(b"")
                    result = subprocess.run(
                        [sys.executable, str(SETUP), *options],
                        cwd=root,
                        env={**env, "INSTALL_STATUS": str(install_status)},
                        capture_output=True,
                        check=False,
                        encoding="utf-8",
                    )
                    self.assertEqual(result.returncode, status, result.stderr)
                    self.assertEqual(
                        log.read_bytes().decode().split("\0")[:-1], expected
                    )
                    self.assertFalse(codex_home.exists())
                    if options == ["--dry-run"]:
                        self.assertIn(source, result.stdout)
                    if expected and status == 0:
                        self.assertIn(str(cli), result.stdout)
