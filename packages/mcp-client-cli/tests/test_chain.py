from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from mcp_client_cli import Registry, ServerConfig
from mcp_client_protocol_impl import ClientError
from mcp_client_protocol_wrap.chain import Chain

SYMBOL = {
    "relative_path": "src/report.py",
    "name_path": "Report/run",
    "body": "def run():\r\n\r\n    check()\r\n    save(x=1)\r\n    check()\r\n",
    "body_location": {"start_line": 10, "end_line": 14},
}


def result(*symbols, status="complete"):
    return {
        "isError": False,
        "structuredContent": {"status": status, "result": list(symbols)},
        "content": [],
    }


class TestEvidence(unittest.TestCase):
    def setUp(self):
        self.chain = Chain()
        self.chain.update({"op": "add", "goals": ["save"]})

    def observe(self, raw):
        return self.chain.observe("tools/call", {"name": "find_symbol"}, raw)

    def record(self, *refs):
        return self.chain.update(
            {
                "op": "record",
                "goal": 1,
                "finding": "writes the file",
                "citations": list(refs),
            }
        )

    def test_partial_results_and_non_symbol_queries_supply_no_evidence(self):
        for raw in (
            result(),
            result(SYMBOL, status="shortened"),
            {**result(SYMBOL), "isError": True},
            result(
                SYMBOL, {**SYMBOL, "body_location": {"start_line": 1, "end_line": 2}}
            ),
            result({**SYMBOL, "body": None}),
            result({**SYMBOL, "body_location": {"start_line": True}}),
        ):
            self.assertNotIn("sources", self.observe(raw))
        self.chain.observe("tools/call", {"name": "search_for_pattern"}, result(SYMBOL))
        self.assertEqual(self.chain.sources, {})

    def test_file_and_function_with_the_same_name_keep_source_positions(self):
        file_hit = {
            "kind": "File",
            "name_path": "report",
            "body_location": {"start_line": 0, "end_line": 35},
        }
        reply = self.observe(result(file_hit, SYMBOL, file_hit, SYMBOL))
        self.assertEqual(reply["sources"], [None, 1, None, 2])
        self.assertEqual(self.record("1=save")["goals"][0]["evidence"][0]["line"], 14)
        self.assertEqual(self.observe(result(SYMBOL))["sources"], [3])

    def test_record_is_atomic_and_requires_unique_lines(self):
        self.assertEqual(self.observe(result(SYMBOL, SYMBOL))["sources"], [1, 2])
        for bad in ("1=check()", "3=save", "1=missing", "1=", "garbage"):
            with self.assertRaises(ClientError):
                self.record("1=run", bad)
            self.assertFalse(self.chain.report()["complete"])
        saved = self.record("1=run", "2=save(x=1)")
        self.assertEqual([e["line"] for e in saved["goals"][0]["evidence"]], [11, 14])
        self.assertTrue(saved["complete"])
        self.assertNotIn(SYMBOL["body"], str(saved))
        self.chain.observe("tools/call", {"name": "activate_project"}, {})
        self.assertEqual(self.chain.summary()["pending"], [1])
        self.assertEqual(self.observe(result(SYMBOL))["sources"], [3])
        with self.assertRaises(ClientError):
            self.record("1=run")

    def test_missing_and_invalid_goals(self):
        with self.assertRaises(ClientError):
            Chain().update({"op": "check"})
        for item in (
            {"op": "add", "goals": ["ok", " "]},
            {"op": "block", "goal": 1, "reason": ""},
            {"op": "reopen", "goal": 0},
        ):
            with self.assertRaises(ClientError):
                self.chain.update(item)
        self.assertEqual(self.chain.summary()["pending"], [1])


# A separate STDIO process. Local chain commands must never be sent here.
SERVER = """
import json, sys
for line in sys.stdin:
    msg=json.loads(line)
    if "id" not in msg:
        continue
    match msg["method"]:
        case "initialize":
            answer={"protocolVersion": "2025-11-25", "capabilities":{"tools":{}}, "serverInfo":{"name":"fixture","version":"1"}}
        case "tools/list":
            answer={"tools":[{"name":"find_symbol","inputSchema":{"type":"object"}}]}
        case "tools/call":
            answer=RAW
        case _:
            raise AssertionError(msg["method"])
    print(json.dumps({"jsonrpc":"2.0","id":msg["id"],"result":answer}), flush=True)
""".replace("RAW", repr(result(SYMBOL)))


class TestChainCLI(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.registry = Path(directory.name) / "registry.json"
        Registry(self.registry).add(
            "serena",
            ServerConfig(
                command=sys.executable, args=["-u", "-c", SERVER], mode="legacy"
            ),
        )
        self.session_id = None

    def tearDown(self):
        if self.session_id:
            self.cli("session", "close", self.session_id, "--discard-chain")

    def cli(self, *args, code=0):
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "from mcp_client_cli.cli import main\nraise SystemExit(main())",
                "--registry",
                str(self.registry),
                *args,
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["ok"], code == 0)
        self.assertNotIn("serena_lines", data)
        return data

    def test_session_progress_guard_and_recovery(self):
        opened = self.cli("session", "open", "serena", "--chain", "entry", "exit")[
            "result"
        ]
        sid = self.session_id = opened["session_id"]
        self.assertEqual(opened["chain"]["pending"], [1, 2])
        reply = self.cli(
            "call",
            "serena",
            "find_symbol",
            "--session",
            sid,
            "--json",
            '{"include_body":true}',
        )
        self.assertEqual(reply["chain"]["sources"], [1])
        self.assertEqual(
            reply["result"]["structuredContent"], result(SYMBOL)["structuredContent"]
        )
        self.assertEqual(
            self.cli("session", "close", sid, code=1)["error"]["code"],
            "chain_incomplete",
        )
        self.assertEqual(
            self.cli("chain", "record", sid, "1", "calls", "1=check()", code=1)[
                "error"
            ]["code"],
            "invalid_citation",
        )
        report = self.cli("chain", "record", sid, "1", "calls", "1=run")["result"]
        self.assertEqual(report["next"], "exit")
        self.cli("chain", "block", sid, "2", "dependency unavailable")
        partial = self.cli("chain", "check", sid, code=1)
        self.assertEqual(partial["result"]["blocked"], [2])
        self.assertFalse(partial["result"]["complete"])
        self.cli("chain", "reopen", sid, "2")
        self.cli("chain", "record", sid, "2", "save result", "1=save(x=1)")
        report = self.cli("chain", "check", sid)["result"]
        self.assertTrue(report["complete"])
        self.assertEqual(report["goals"][1]["evidence"][0]["line"], 14)
        self.assertEqual(self.cli("session", "close", sid)["result"]["state"], "closed")
        self.session_id = None

    def test_opt_in_and_discard(self):
        sid = self.session_id = self.cli("session", "open", "serena")["result"][
            "session_id"
        ]
        reply = self.cli(
            "request",
            "serena",
            "tools/call",
            "--session",
            sid,
            "--json",
            '{"name":"find_symbol"}',
        )
        self.assertNotIn("chain", reply)
        self.assertEqual(
            reply["result"]["structuredContent"], result(SYMBOL)["structuredContent"]
        )
        self.cli("chain", "add", sid, "goal")
        status = self.cli("session", "status", sid)["result"]
        self.assertFalse(status["chain"]["complete"])
        closed = self.cli("session", "close", sid, "--discard-chain")["result"]
        self.assertEqual(closed["state"], "closed")
        self.assertFalse(closed["chain"]["complete"])
        self.session_id = None

    def test_batch_keeps_only_the_original_body(self):
        reply = self.cli("batch", "serena", "--json", '[{"tool":"find_symbol"}]')
        self.assertNotIn("serena_lines", reply["items"][0])
        self.assertEqual(
            reply["items"][0]["result"]["structuredContent"],
            result(SYMBOL)["structuredContent"],
        )
