from __future__ import annotations

import os
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "scripts" / "install-to-uv-tool.py"


@unittest.skipUnless(Path("/bin/bash").is_file(), "requires Bash")
class UvToolInstallTests(unittest.TestCase):
    def test_installed_cli_help_uses_executable_name(self) -> None:
        cli = Path(sysconfig.get_path("scripts")) / "mcp-client-cli"
        usage = subprocess.check_output([cli, "--help"], text=True)
        self.assertTrue(usage.startswith("usage: mcp-client-cli "), usage)

    def test_installs_from_local_source_and_verifies_the_cli(self) -> None:
        with tempfile.TemporaryDirectory(prefix="uv tool install ") as directory:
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
            cli = bin_dir / "mcp-client-cli"
            cli.write_text(
                '#!/bin/bash\nprintf "%s\\0" "${0##*/}" "$@" >> "$CALL_LOG"\n'
                'printf "usage: %s [-h]\\n" "${0##*/}"\n',
                encoding="utf-8",
            )
            for path in (uv, cli):
                path.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{root}:/usr/bin:/bin",
                "TOOL_BIN": str(bin_dir),
                "CALL_LOG": str(log),
            }
            source = str(ROOT / "packages" / "mcp-client-cli")
            install = ["tool", "install", "--managed-python"]
            package = [
                "--reinstall-package",
                "mcp-client-cli",
                "--reinstall-package",
                "mcp-client-core",
                "--reinstall-package",
                "mcp-servers-config",
                source,
            ]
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
                        [sys.executable, str(INSTALLER), *options],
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
                    if options == ["--dry-run"]:
                        self.assertIn(source, result.stdout)
                        self.assertIn("mcp-client-core", result.stdout)
                        self.assertIn("mcp-servers-config", result.stdout)
                        self.assertIn("uv tool install", result.stdout)
                        self.assertIn(f"{cli.name} --help", result.stdout)
                    if expected and status == 0:
                        self.assertIn(str(cli), result.stdout)
