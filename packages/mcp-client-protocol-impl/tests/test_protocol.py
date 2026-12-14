"""Exercise both protocol versions directly, without a registry or supervisor."""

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

FIXTURE = Path(__file__).resolve().parents[3] / "tests/fixtures/mcp_client_stdio.py"


class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    async def test_standard_methods_on_both_versions_and_pagination(self):
        for legacy, version in ((False, "2026-07-28"), (True, "2025-11-25")):
            args = ["-B", str(FIXTURE)]
            if legacy:
                args.append("--legacy-only")
            async with connect(
                StdioParameters(command=sys.executable, args=args)
            ) as session:
                self.assertEqual(session.protocol_version, version)
                self.assertIn("tools", session.server_capabilities)
                for method in ("server/info", "tools/schema"):
                    with self.assertRaises(ClientError) as failed:
                        await session.request(method)
                    self.assertEqual(failed.exception.code, "unsupported_method")
                listing = await session.request("tools/list")
                self.assertTrue(listing["nextCursor"])
                self.assertEqual([tool["name"] for tool in listing["tools"]], ["echo"])
                page = await session.request(
                    "tools/list", {"cursor": listing["nextCursor"]}
                )
                self.assertIn("state", [tool["name"] for tool in page["tools"]])
                extra = await session.request(
                    "tools/call", {"name": "extra", "arguments": {"label": "available"}}
                )
                self.assertEqual(extra["structuredContent"]["value"], "available")
                with self.assertRaises(ClientError) as rpc:
                    await session.request(
                        "tools/call",
                        {"name": "echo", "arguments": {"label": "rpc-error"}},
                    )
                self.assertEqual(
                    (rpc.exception.code, rpc.exception.rpc_code), ("rpc_error", -32602)
                )
                for method, params, key in (
                    ("resources/list", {}, "resources"),
                    ("resources/templates/list", {}, "resourceTemplates"),
                    ("resources/read", {"uri": "fixture://entry"}, "contents"),
                    ("prompts/list", {}, "prompts"),
                    ("prompts/get", {"name": "welcome"}, "messages"),
                    (
                        "completion/complete",
                        {
                            "ref": {"type": "ref/prompt", "name": "welcome"},
                            "argument": {"name": "person", "value": "Al"},
                        },
                        "completion",
                    ),
                ):
                    with self.subTest(version=version, method=method):
                        self.assertTrue((await session.request(method, params))[key])
                if legacy:
                    await session.request("ping")
                    await session.request(
                        "resources/subscribe", {"uri": "fixture://entry"}
                    )
                    await session.request(
                        "resources/unsubscribe", {"uri": "fixture://entry"}
                    )

    async def test_input_callback_in_legacy_and_modern_protocols(self):
        for mode in ("legacy", "auto"):
            options = ClientOptions(
                mode=mode, elicitation=True, sampling=True, roots=(self.root,)
            )
            events = []

            async def reply(event):
                events.append(event)
                if event["method"] == "sampling/createMessage":
                    return {
                        "role": "assistant",
                        "model": "test",
                        "content": {"type": "text", "text": "sampled"},
                    }
                return {"action": "accept", "content": {"label": mode}}

            async with connect(
                StdioParameters(command=sys.executable, args=["-B", str(FIXTURE)]),
                options=options,
                on_input=reply,
            ) as session:
                first = await session.request("tools/list")
                await session.request("tools/list", {"cursor": first["nextCursor"]})
                response = await session.request("tools/call", {"name": "ask"})
                assisted = await session.request("tools/call", {"name": "assist"})
            self.assertEqual(response["structuredContent"]["value"], mode)
            self.assertEqual(
                assisted["structuredContent"]["value"],
                {"root": self.root.as_uri(), "sample": "sampled"},
            )
            self.assertEqual(
                [event["method"] for event in events],
                ["elicitation/create", "sampling/createMessage"],
            )
