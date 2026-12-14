from __future__ import annotations

import asyncio
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_client_protocol_wrap import (
    ClientError,
    Registry,
    ServerConfig,
    commands,
    execute,
    execute_batch,
    open_session,
)

FIXTURE = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "mcp_client_stdio.py"
)


class StandaloneMCPClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.registry = Registry(self.root / "servers.json")
        self.marker = self.root / "launches"
        self.config = ServerConfig(
            command=sys.executable,
            args=["-B", str(FIXTURE), "--marker", str(self.marker)],
            cwd=self.root,
        )
        self.registry.add("fixture", self.config)

    async def test_command_preserves_tool_failure_without_cli(self):
        reply = await commands.run_command(
            commands.Request.for_tool({"server": "fixture"}, "broken", {}),
            registry_path=self.registry.path,
        )
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "tool_error")
        self.assertTrue(reply["result"]["isError"])

    async def test_schema_and_call_discover_later_pages(self):
        async with open_session(self.registry, "fixture") as session:
            schema = await session.request("tools/schema", {"name": "state"})
            self.assertEqual(schema["inputSchema"]["type"], "object")
            result = await session.request(
                "tools/call", {"name": "extra", "arguments": {"label": "available"}}
            )
            self.assertEqual(result["structuredContent"]["value"], "available")
            with self.assertRaises(ClientError) as failed:
                await session.request("tools/call", {"name": "missing"})
            self.assertEqual(failed.exception.code, "tool_not_found")

    async def test_update_delete_readd_and_project_isolation(self):
        other_dir = self.root / "other"
        other_dir.mkdir()
        self.registry.add("other", self.config.model_copy(update={"cwd": other_dir}))
        async with (
            open_session(self.registry, "fixture") as first,
            open_session(self.registry, "other") as second,
        ):
            self.assertFalse(self.marker.exists())
            a, b = await asyncio.gather(
                *(
                    session.request("tools/call", {"name": "state"})
                    for session in (first, second)
                )
            )
            a, b = (value["structuredContent"]["value"] for value in (a, b))
            self.assertNotEqual(a["pid"], b["pid"])
            self.assertEqual((a["cwd"], b["cwd"]), (str(self.root), str(other_dir)))
            self.assertEqual((a["calls"], b["calls"]), (1, 1))
            self.registry.update(
                "fixture",
                self.config.model_copy(
                    update={"args": [*self.config.args, "--flavor", "updated"]}
                ),
            )
            old = await first.request("tools/call", {"name": "state"})
            new = await execute(
                self.registry, "fixture", "tools/call", {"name": "state"}
            )
            self.assertEqual(old["structuredContent"]["value"]["flavor"], "original")
            self.assertEqual(new["structuredContent"]["value"]["flavor"], "updated")
            self.registry.remove("fixture")
            self.registry.add("fixture", self.config)
            with self.assertRaises(ClientError) as failure:
                await first.request("tools/list")
            self.assertEqual(failure.exception.code, "server_removed")
            await asyncio.wait_for(first.wait_closed(), 5)
            self.assertFalse(second.closed)

    async def test_batch_preserves_order_and_tool_error(self):
        requests = [
            {"method": "tools/call", "params": {"name": name}}
            for name in ("state", "state", "broken", "echo")
        ]
        reply = await execute_batch(self.registry, "fixture", requests)
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["skipped"], 1)
        self.assertEqual(reply["items"][2]["error"]["code"], "tool_error")
        self.assertTrue(reply["items"][2]["result"]["isError"])
        a, b = [
            item["result"]["structuredContent"]["value"] for item in reply["items"][:2]
        ]
        self.assertEqual(a["pid"], b["pid"])
        self.assertEqual((a["calls"], b["calls"]), (1, 2))
        self.assertEqual(len(self.marker.read_text().splitlines()), 1)

    async def test_batch_validates_bindings_and_preserves_completed_results(self):
        with self.assertRaises(ClientError) as invalid:
            await execute_batch(
                self.registry,
                "fixture",
                [
                    {"tool": "state"},
                    {"tool": "echo", "bind": {"label": {"path": [1, "result"]}}},
                ],
            )
        self.assertEqual(invalid.exception.code, "invalid_request")
        self.assertFalse(self.marker.exists())

        reply = await execute_batch(
            self.registry,
            "fixture",
            [
                {"tool": "echo"},
                {
                    "tool": "echo",
                    "bind": {
                        "label": {
                            "path": [0, "content", 0, "text"],
                            "between": ["missing start", "missing end"],
                        }
                    },
                },
                {"tool": "state"},
            ],
        )
        self.assertTrue(reply["items"][0]["ok"])
        self.assertEqual(reply["items"][1]["error"]["code"], "invalid_binding")
        self.assertEqual(reply["skipped"], 1)

    async def test_progress_ignores_idle_timeout_and_pending_request_cancels(self):
        self.registry.update(
            "fixture", self.config.model_copy(update={"idle_timeout": 0.3})
        )
        progress = asyncio.Event()

        async def on_event(event):
            if event["type"] == "progress":
                progress.set()

        async with open_session(self.registry, "fixture", on_event=on_event) as session:
            value = await session.request("tools/call", {"name": "slow"})
            self.assertTrue(progress.is_set())
            self.assertEqual(value["structuredContent"]["value"], "finished")
            progress.clear()
            pending = asyncio.create_task(
                session.request("tools/call", {"name": "slow"})
            )
            await asyncio.wait_for(progress.wait(), 5)
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
            await asyncio.wait_for(session.wait_closed(), 5)

    async def test_startup_request_and_session_deadlines(self):
        hanging = self.config.model_copy(
            update={
                "startup_timeout": 0.25,
                "args": [*self.config.args, "--hang-start"],
            }
        )
        self.registry.update("fixture", hanging)
        with self.assertRaises(ClientError) as failure:
            await execute(self.registry, "fixture", "tools/list")
        self.assertEqual(failure.exception.code, "startup_timeout")
        self.registry.update(
            "fixture", self.config.model_copy(update={"request_timeout": 0.12})
        )
        with self.assertRaises(ClientError) as failure:
            await execute(self.registry, "fixture", "tools/call", {"name": "slow"})
        self.assertEqual(failure.exception.code, "request_timeout")
        self.assertTrue(failure.exception.outcome_unknown)
        self.registry.update(
            "fixture", self.config.model_copy(update={"max_session_age": 0.2})
        )
        async with open_session(self.registry, "fixture") as session:
            await asyncio.wait_for(session.wait_closed(), 5)
            self.assertTrue(session.closed)
