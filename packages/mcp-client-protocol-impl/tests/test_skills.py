"""Skills request/response checks over a real, offline STDIO transport."""

import json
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

FIXTURE = Path(__file__).resolve().parents[3] / "tests/fixtures/skills_stdio.py"
EXT = "io.modelcontextprotocol/skills"
CAPABILITIES = {"resources": {}, "extensions": {EXT: {"directoryRead": True}}}
ROOT = "skill://example/review"
ENTRY = ROOT + "/SKILL.md"
DIRECTORY = "resources/directory/read"
SKILL = {
    "uri": ENTRY,
    "frontmatter": {
        "name": "review",
        "description": "Review code",
        "metadata": {"x": [False, None]},
    },
    "resources": "dynamic",
    "_meta": {"label": "one"},
}
COMPLETE = {
    "resultType": "complete",
    "ttlMs": 500,
    "cacheScope": "public",
    "_meta": {"source": "fixture"},
}


class SkillTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def connect(self, *replies, capabilities=CAPABILITIES, mode="auto"):
        return connect(
            StdioParameters(
                command=sys.executable,
                args=[
                    "-B",
                    str(FIXTURE),
                    json.dumps(capabilities),
                    json.dumps(replies),
                ],
                cwd=self.root,
            ),
            options=ClientOptions(mode=mode),
        )

    def sent(self):
        return [
            json.loads(line)
            for line in (self.root / "requests.jsonl").read_text().splitlines()
        ]

    async def test_explicit_pages_keep_metadata_and_nested_duplicate_names(self):
        nested = {**SKILL, "uri": ROOT + "/review/SKILL.md"}
        pages = [
            {**COMPLETE, "skills": [], "nextCursor": ""},
            {
                **COMPLETE,
                "skills": [SKILL, nested],
                "ttlMs": 0,
                "cacheScope": "private",
                "_meta": {"page": 2},
            },
            {
                **COMPLETE,
                "resources": [
                    {
                        "name": "review",
                        "uri": ROOT + "/review",
                        "mimeType": "inode/directory",
                        "_meta": {"flag": True},
                    }
                ],
                "nextCursor": " a+/= ",
            },
            {**COMPLETE, "resources": [], "ttlMs": 20},
        ]
        connection = self.connect(*({"result": page} for page in pages))
        async with connection as session:
            for method, params, first, second in (
                ("skills/list", {}, *pages[:2]),
                (DIRECTORY, {"uri": ROOT}, *pages[2:]),
            ):
                page = await session.request(method, params)
                self.assertEqual(page, first)
                self.assertEqual(
                    await session.request(
                        method, {**params, "cursor": page["nextCursor"]}
                    ),
                    second,
                )
        requests = self.sent()
        self.assertEqual(
            [m["method"] for m in requests],
            ["skills/list", "skills/list", DIRECTORY, DIRECTORY],
        )
        self.assertEqual(requests[1]["params"]["cursor"], "")
        self.assertEqual(requests[3]["params"]["cursor"], " a+/= ")
        for message in requests:
            meta = message["params"]["_meta"]
            self.assertEqual(
                meta["io.modelcontextprotocol/protocolVersion"], "2026-07-28"
            )
            self.assertIn("name", meta["io.modelcontextprotocol/clientInfo"])
            self.assertIsInstance(
                meta["io.modelcontextprotocol/clientCapabilities"], dict
            )

    async def test_direct_unlisted_lookup_and_on_demand_file(self):
        uri = "github://Org/repo/review/SKILL.md"
        file = "github://Org/repo/review/references/a.md"
        manifest = [
            {"uri": path, "size": 12, "digest": "sha256:" + "a" * 64}
            for path in (uri, file)
        ]
        skill = {**SKILL, "uri": uri, "resources": manifest}
        connection = self.connect(
            {"result": {**COMPLETE, "skill": skill}},
            {"result": {**COMPLETE, "contents": [{"uri": file, "text": "example"}]}},
            {"result": {**COMPLETE, "skills": []}},
            capabilities={"resources": {}, "extensions": {EXT: {}}},
        )
        async with connection as session:
            result = await session.request("skills/get", {"uri": uri})
            self.assertEqual(result["skill"], skill)
            self.assertEqual(len(self.sent()), 1)
            read = await session.request("resources/read", {"uri": file})
            self.assertEqual(read["contents"][0]["text"], "example")
            self.assertEqual((await session.request("skills/list"))["skills"], [])
            with self.assertRaises(ClientError) as failed:
                await session.request(DIRECTORY, {"uri": ROOT})
            self.assertEqual(failed.exception.code, "unsupported_capability")
        self.assertEqual(
            [m["method"] for m in self.sent()],
            ["skills/get", "resources/read", "skills/list"],
        )
        self.assertEqual(self.sent()[1]["params"]["uri"], file)

    async def test_no_request_without_version_or_capability(self):
        for name, caps in (
            ("legacy", {"resources": {}}),
            ("missing", {"resources": {}}),
            ("no-resources", {"extensions": {EXT: {}}}),
        ):
            connection = self.connect(
                capabilities=caps,
                mode="legacy" if name == "legacy" else "auto",
            )
            async with connection as session:
                for method, params in (
                    ("skills/list", {}),
                    ("skills/get", {"uri": ENTRY}),
                    (DIRECTORY, {"uri": ROOT}),
                ):
                    with self.assertRaises(ClientError) as failed:
                        await session.request(method, params)
                    self.assertEqual(
                        failed.exception.code,
                        "unsupported_method"
                        if name == "legacy"
                        else "unsupported_capability",
                    )
        self.assertEqual(self.sent(), [])

    async def test_bad_parameters_and_responses(self):
        bad_digest = {"uri": ENTRY, "digest": "abc", "size": 1}
        bad_skill = {**SKILL, "resources": [bad_digest]}
        grandchild = {"name": "file", "uri": ROOT + "/dir/file"}
        bad = [
            (
                "skills/list",
                {},
                {k: v for k, v in {**COMPLETE, "skills": []}.items() if k != missing},
            )
            for missing in ("resultType", "ttlMs", "cacheScope")
        ] + [
            ("skills/list", {}, {**COMPLETE, "skills": [], "nextCursor": 1}),
            ("skills/list", {}, {**COMPLETE, "skills": [bad_skill]}),
            (
                "skills/get",
                {"uri": ENTRY},
                {**COMPLETE, "skill": {**SKILL, "frontmatter": {}}},
            ),
            (
                "skills/get",
                {"uri": ENTRY},
                {**COMPLETE, "skill": {**SKILL, "uri": "skill://review/SKILL.md"}},
            ),
            (DIRECTORY, {"uri": ROOT}, {**COMPLETE, "resources": [grandchild]}),
        ]
        connection = self.connect(*({"result": reply} for _, _, reply in bad))
        async with connection as session:
            for method, params in (
                ("skills/get", {"uri": ROOT}),
                ("skills/get", {"uri": "relative/SKILL.md"}),
                ("skills/list", {"cursor": None}),
                ("skills/list", {"limit": 1}),
                (DIRECTORY, {"uri": ROOT + "/"}),
                (DIRECTORY, {"uri": ROOT, "cursor": False}),
            ):
                with self.assertRaises(ClientError) as failed:
                    await session.request(method, params)
                self.assertEqual(failed.exception.code, "invalid_params")
            self.assertEqual(self.sent(), [])
            for method, params, _ in bad:
                with self.assertRaises(ClientError) as failed:
                    await session.request(method, params)
                self.assertEqual(failed.exception.code, "protocol_error")

    async def test_single_request_preserves_rpc_error(self):
        connection = self.connect(
            {"error": {"code": -32602, "message": "Unknown Skill"}}
        )
        async with connection as session:
            with self.assertRaises(ClientError) as failed:
                await session.request("skills/get", {"uri": ENTRY})
        self.assertEqual(
            (failed.exception.code, failed.exception.rpc_code), ("rpc_error", -32602)
        )
