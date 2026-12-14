from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_client_cli import Registry, ServerConfig

FIXTURE = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "mcp_client_stdio.py"
)


async def _stop_cli(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        process.kill()
        await process.wait()


class MCPClientWorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name).resolve()
        self.registry = Registry(self.project / "servers.json")

        self.registry.add(
            "fixture",
            ServerConfig(
                command=sys.executable,
                args=["-B", str(FIXTURE)],
                cwd=self.project,
                elicitation=True,
            ),
        )

    async def close_fixture(self, session_id):
        await self.cli_result(await self.spawn_cli("session", "close", session_id))

    async def spawn_cli(self, *args):
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-B",
            "-m",
            "mcp_client_cli.cli",
            "--registry",
            str(self.registry.path),
            *args,
            cwd=self.project,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self.addAsyncCleanup(_stop_cli, process)
        return process

    async def cli_result(self, process):
        stdout, stderr = await asyncio.wait_for(process.communicate(), 15)
        self.assertEqual(process.returncode, 0, (stdout, stderr))
        return json.loads(stdout)

    async def test_respond_from_another_cli_to_input_required_event(self):
        opened = await self.cli_result(
            await self.spawn_cli("session", "open", "fixture")
        )
        session = opened["result"]["session_id"]
        self.addAsyncCleanup(self.close_fixture, session)
        call = await self.spawn_cli(
            "--events",
            "session",
            "request",
            session,
            "tools/call",
            "--json",
            '{"name":"ask"}',
        )
        assert call.stdout is not None
        record = json.loads(await asyncio.wait_for(call.stdout.readline(), 15))
        self.assertEqual(record["type"], "event")
        event = record["event"]
        self.assertEqual(event["type"], "input_required")
        self.assertEqual(event["method"], "elicitation/create")

        status = await self.cli_result(
            await self.spawn_cli("session", "status", session)
        )
        self.assertEqual(status["result"]["state"], "busy")
        self.assertEqual(status["result"]["pending_inputs"], [event])
        response = json.dumps(
            {
                "input_id": event["input_id"],
                "response": {"action": "accept", "content": {"label": "another CLI"}},
            }
        )
        acknowledged = await self.cli_result(
            await self.spawn_cli("session", "respond", session, "--json", response)
        )
        self.assertTrue(acknowledged["result"]["accepted"])
        final = await self.cli_result(call)
        self.assertEqual(final["result"]["structuredContent"]["value"], "another CLI")
