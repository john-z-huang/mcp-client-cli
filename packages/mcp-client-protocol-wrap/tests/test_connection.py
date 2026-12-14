"""Verify the wrapper's local methods and the exact requests sent over STDIO."""

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_client_protocol_wrap import ClientError, Registry, ServerConfig, open_session

FIXTURE = Path(__file__).resolve().parents[3] / "tests/fixtures/extensions_stdio.py"


class ConnectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def session(self, mode="catalog", *, on_event=None, **config):
        registry = Registry(self.root / "servers.json")
        registry.add(
            "fixture",
            ServerConfig(
                command=sys.executable,
                args=["-B", str(FIXTURE), mode],
                cwd=self.root,
                **config,
            ),
        )
        return open_session(registry, "fixture", on_event=on_event)

    async def test_local_info_validation_and_cache_without_event_handler(self):
        async with self.session() as session:
            info = await session.request("server/info")
            self.assertIn("tools", info["capabilities"])
            for method, params in (
                ("tools/call", {"name": 123}),
                ("tools/call", {"name": "demo", "arguments": []}),
                ("tools/schema", {"name": "demo", "arguments": {}}),
            ):
                with self.assertRaises(ClientError) as failed:
                    await session.request(method, params)
                self.assertEqual(failed.exception.code, "invalid_params")
            log = self.root / "requests.jsonl"
            self.assertFalse(log.exists())
            await session.request("tools/schema", {"name": "demo"})
            await session.request(
                "tools/call", {"name": "demo", "arguments": {"refresh": True}}
            )
            await session.request("tools/call", {"name": "demo"})
            await session.request(
                "subscriptions/listen", {"notifications": {"toolsListChanged": True}}
            )
            await session.request("tools/call", {"name": "demo"})
        requests = [json.loads(line) for line in log.read_text().splitlines()]
        self.assertEqual(
            [item["method"] for item in requests],
            [
                "tools/list",
                "tools/call",
                "tools/list",
                "tools/call",
                "subscriptions/listen",
                "tools/list",
                "tools/call",
            ],
        )
        for item in requests:
            self.assertNotIn("progressToken", item["params"].get("_meta", {}))

    async def test_schema_rejects_repeated_empty_cursor(self):
        async with self.session("repeat") as session:
            with self.assertRaises(ClientError) as failed:
                await session.request("tools/schema", {"name": "missing"})
            self.assertEqual(failed.exception.code, "protocol_error")

    async def test_task_cancellation_closes_managed_session(self):
        started = asyncio.Event()

        async def on_event(event):
            if event["type"] == "task" and event["status"] == "working":
                started.set()

        async with self.session("hanging", tasks=True, on_event=on_event) as session:
            call = asyncio.create_task(session.request("tools/call", {"name": "demo"}))
            await asyncio.wait_for(started.wait(), 5)
            call.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await call
            await asyncio.wait_for(session.wait_closed(), 5)
        self.assertEqual((self.root / "cancelled").read_text(), "fixture-task")
