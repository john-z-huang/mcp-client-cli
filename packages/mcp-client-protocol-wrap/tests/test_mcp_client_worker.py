from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_client_protocol_wrap import ClientError, Registry, ServerConfig
from mcp_client_protocol_wrap.worker import open_worker, worker_request

FIXTURE = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "mcp_client_stdio.py"
)


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class MCPClientWorkerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.project = Path(directory.name).resolve()
        self.registry = Registry(self.project / "servers.json")

    async def open_fixture(self, **options):
        self.registry.add(
            "fixture",
            ServerConfig(
                command=sys.executable,
                args=["-B", str(FIXTURE)],
                cwd=self.project,
                **options,
            ),
        )
        opened = await open_worker(self.registry, "fixture")
        self.addAsyncCleanup(self.close_fixture, opened["session_id"])
        return opened

    async def close_fixture(self, session_id):
        try:
            await worker_request(session_id, "close")
        except ClientError as error:
            if error.code != "session_unavailable":
                raise

    async def test_idle_session_reclaims_worker_and_its_stdio_server(self):
        opened = await self.open_fixture(idle_timeout=1.5)
        session_id = opened["session_id"]
        result = await worker_request(
            session_id, "request", {"method": "tools/call", "params": {"name": "state"}}
        )
        worker_pid = opened["pid"]
        server_pid = result["structuredContent"]["value"]["pid"]
        async with asyncio.timeout(10):
            while _running(worker_pid) or _running(server_pid):
                await asyncio.sleep(0.05)
        with self.assertRaises(ClientError) as closed:
            await worker_request(session_id, "status")
        self.assertEqual(closed.exception.code, "session_unavailable")
