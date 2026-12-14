from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mcp_client_cli import ClientError
from mcp_client_cli.arguments import parse_args
from mcp_client_protocol_wrap import commands


class ArgumentTests(unittest.TestCase):
    def test_file_parameters_and_session_target(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "arguments.json"
            path.write_text('{"count":2,"enabled":true}', encoding="utf-8")
            args = parse_args(
                [
                    "--events",
                    "call",
                    "fixture",
                    "echo",
                    "--file",
                    str(path),
                    "--session",
                    "existing",
                ]
            )
        self.assertTrue(args.events)
        self.assertEqual(
            args.command,
            commands.Request(
                commands.SessionTarget("existing", "fixture"),
                "tools/call",
                {"name": "echo", "arguments": {"count": 2, "enabled": True}},
            ),
        )

    def test_invalid_inputs_are_rejected_during_parsing(self):
        for options, code in (
            (["--arg", "x", "1", "--arg", "x", "2"], "invalid_request"),
            (["--json", "{"], "invalid_json"),
            (["--server-args", "[1]"], "invalid_arguments"),
            (["--session", "existing", "--mode", "legacy"], "invalid_arguments"),
        ):
            with self.subTest(options=options):
                with self.assertRaises(ClientError) as failure:
                    parse_args(["call", "fixture", "echo", *options])
                self.assertEqual(failure.exception.code, code)
