"""Offline interoperability checks for the modern protocol extensions."""

from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_client_protocol_impl import (
    ClientError,
    ClientOptions,
    StdioParameters,
    connect,
)

FIXTURE = Path(__file__).resolve().parents[3] / "tests/fixtures/extensions_stdio.py"
SUBSCRIPTION_ID = "io.modelcontextprotocol/subscriptionId"


class MCPClientExtensionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def connect(self, *, mode="normal", tasks=False, **callbacks):
        return connect(
            StdioParameters(
                command=sys.executable,
                args=["-B", str(FIXTURE), mode],
                cwd=self.root,
            ),
            options=ClientOptions(tasks=tasks, elicitation=True),
            **callbacks,
        )

    async def test_tasks_opt_in_and_terminal_result_after_input(self):
        events = []

        async def on_event(event):
            events.append(event)

        async def on_input(event):
            self.assertEqual(event["method"], "elicitation/create")
            return {"action": "accept", "content": {"label": "ready"}}

        async with self.connect(
            tasks=True, on_event=on_event, on_input=on_input
        ) as session:
            result = await session.request("tools/call", {"name": "demo"})
        self.assertEqual(result["structuredContent"], {"value": "ready"})
        self.assertEqual(
            [event["status"] for event in events],
            ["working", "input_required", "completed"],
        )

    async def test_tasks_default_off(self):
        async with self.connect() as session:
            result = await session.request("tools/call", {"name": "demo"})
        self.assertEqual(result["structuredContent"], {"value": "inline"})

    async def test_unadvertised_task_result_is_rejected(self):
        async with self.connect(mode="unadvertised", tasks=True) as session:
            with self.assertRaises(ClientError) as failed:
                await session.request("tools/call", {"name": "demo"})
        self.assertEqual(failed.exception.code, "protocol_error")
        self.assertTrue(failed.exception.outcome_unknown)

    async def test_cancelling_call_sends_task_cancel(self):
        started = asyncio.Event()

        async def on_event(event):
            if event["type"] == "task" and event["status"] == "working":
                started.set()

        async with self.connect(
            mode="hanging", tasks=True, on_event=on_event
        ) as session:
            calling = asyncio.create_task(
                session.request("tools/call", {"name": "demo"})
            )
            await asyncio.wait_for(started.wait(), 5)
            calling.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await calling
        self.assertEqual((self.root / "cancelled").read_text(), "fixture-task")

    async def test_subscription_ack_and_change_emitted_once(self):
        events = []

        async def on_event(event):
            events.append(event)

        async with self.connect(on_event=on_event) as session:
            response = await session.request(
                "subscriptions/listen", {"notifications": {"toolsListChanged": True}}
            )
        self.assertEqual(response["notifications"], {"toolsListChanged": True})
        self.assertEqual(
            [event["type"] for event in events], ["subscription", "notification"]
        )
        self.assertEqual(events[1]["method"], "notifications/tools/list_changed")
        self.assertEqual(
            events[1]["params"]["_meta"][SUBSCRIPTION_ID], response["subscriptionId"]
        )
