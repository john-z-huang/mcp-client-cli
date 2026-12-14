from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_client_cli import Registry, ServerConfig, execute
from mcp_client_protocol_wrap.registry_file import edit_registry

FIXTURE = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "mcp_client_stdio.py"
)


class MCPClientCLITests(unittest.IsolatedAsyncioTestCase):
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

    async def cli_stdout(self, *args, expected=0, stdin=None, registry_path=None):
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-B",
            "-m",
            "mcp_client_cli.cli",
            "--registry",
            str(registry_path or self.registry.path),
            *args,
            stdin=asyncio.subprocess.PIPE
            if stdin is not None
            else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.root,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(stdin), 15)
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        self.assertEqual(process.returncode, expected, (stdout, stderr))
        return stdout

    async def cli(self, *args, **kwargs):
        stdout = await self.cli_stdout(*args, **kwargs)
        return [json.loads(line) for line in stdout.splitlines()]

    async def test_cli_outputs_utf8_json(self):
        label = '中文🌏\n"引号"\\路径'
        with patch.dict(os.environ, PYTHONIOENCODING="ascii"):
            stdout = await self.cli_stdout(
                "call", "fixture", "echo", "--arg", "label", label
            )
        self.assertIn("中文🌏".encode("utf-8"), stdout)
        self.assertEqual(stdout.count(b"\n"), 1)
        self.assertEqual(
            json.loads(stdout)["result"]["structuredContent"]["value"], label
        )

    async def test_registered_id_precedes_path_and_direct_calls_do_not_register(self):
        program = self.root / "fixture"
        program.write_text("#!/usr/bin/env python3\n" + FIXTURE.read_text())
        program.chmod(0o700)
        missing = self.root / "unused.json"
        path = os.pathsep.join((str(self.root), str(Path(sys.executable).parent)))
        with patch.dict(os.environ, {"PATH": path}):
            saved = await self.cli("call", "fixture", "state")
            self.assertEqual(
                self.marker.read_text().strip(),
                str(saved[0]["result"]["structuredContent"]["value"]["pid"]),
            )
            direct = await self.cli("server", "info", "fixture", registry_path=missing)
            self.assertEqual(
                direct[0]["result"]["serverInfo"]["name"], "offline-fixture"
            )
            unknown = await self.cli(
                "registry", "get", "fixture", registry_path=missing, expected=1
            )
            self.assertEqual(unknown[0]["error"]["code"], "server_not_found")
            self.assertFalse(missing.exists())

        reply = await self.cli(
            "request",
            "./fixture",
            "tools/call",
            "--server-args",
            '["--flavor","direct path"]',
            "--json",
            '{"name":"state"}',
        )
        self.assertEqual(
            reply[0]["result"]["structuredContent"]["value"]["flavor"], "direct path"
        )
        self.assertEqual(
            (await self.cli("registry", "list"))[0]["result"]["servers"], ["fixture"]
        )

    async def test_direct_batch_and_session_keep_the_launch_configuration(self):
        options = (
            "--server-args",
            json.dumps([*self.config.args, "--flavor", "direct"]),
        )
        batch = await self.cli(
            "batch",
            sys.executable,
            *options,
            "--mode",
            "legacy",
            "--json",
            '[{"tool":"echo","arguments":{"label":"ok"}},{"tool":"state"}]',
        )
        self.assertEqual(
            batch[0]["items"][0]["result"]["structuredContent"]["value"], "ok"
        )
        self.assertEqual(
            batch[0]["items"][1]["result"]["structuredContent"]["value"]["flavor"],
            "direct",
        )
        program = self.root / "local-python"
        program.symlink_to(sys.executable)
        variable = "MCP_CLIENT_SESSION_FIXTURE"
        with patch.dict(os.environ, {"PATH": str(self.root), variable: "forwarded"}):
            opened = await self.cli(
                "session",
                "open",
                program.name,
                *options,
                "--pass-env",
                variable,
            )
        token = opened[0]["result"]["session_id"]
        try:
            self.assertEqual(len(self.marker.read_text().splitlines()), 1)
            self.registry.add(program.name, self.config)
            states = []
            for _ in range(2):
                reply = await self.cli(
                    "call", program.name, "state", "--session", token
                )
                states.append(reply[0]["result"]["structuredContent"]["value"])
            self.assertEqual(states[0]["flavor"], "direct")
            self.assertEqual(states[0]["environment"], "forwarded")
            self.assertEqual(states[0]["pid"], states[1]["pid"])
            self.assertEqual(len(self.marker.read_text().splitlines()), 2)
        finally:
            await self.cli("session", "close", token)

    async def test_direct_launch_errors_do_not_fall_back_to_another_server(self):
        for target, options, code, status in (
            (str(self.registry.path), (), "server_not_found", 1),
            ("fixture", ("--mode", "legacy"), "invalid_arguments", 2),
            (sys.executable, ("--server-args", "[1]"), "invalid_arguments", 2),
        ):
            reply = await self.cli("server", "info", target, *options, expected=status)
            self.assertEqual(reply[0]["error"]["code"], code)
        self.assertFalse(self.marker.exists())

    async def test_skill_requests_in_session_and_batch(self):
        caps = {
            "resources": {},
            "extensions": {"io.modelcontextprotocol/skills": {"directoryRead": True}},
        }
        root = "skill://review"
        entry = {
            "uri": root + "/SKILL.md",
            "frontmatter": {"name": "review", "description": "Review code"},
            "resources": "dynamic",
        }

        def register(name, *results):
            replies = [
                {
                    "result": {
                        "resultType": "complete",
                        "ttlMs": 10,
                        "cacheScope": "public",
                        **result,
                    }
                }
                for result in results
            ]
            self.registry.add(
                name,
                ServerConfig(
                    command=sys.executable,
                    args=[
                        "-B",
                        str(FIXTURE.with_name("skills_stdio.py")),
                        json.dumps(caps),
                        json.dumps(replies),
                    ],
                    cwd=self.root,
                ),
            )

        register("browse", {"skill": entry}, {"resources": []})
        token = (await self.cli("session", "open", "browse"))[0]["result"]["session_id"]
        try:
            for method, uri, key, expected in (
                ("skills/get", entry["uri"], "skill", entry),
                ("resources/directory/read", root, "resources", []),
            ):
                reply = await self.cli(
                    "request",
                    "browse",
                    method,
                    "--session",
                    token,
                    "--json",
                    json.dumps({"uri": uri}),
                )
                self.assertEqual(reply[0]["result"][key], expected)
        finally:
            await self.cli("session", "close", token)

        register("pages", {"skills": [], "nextCursor": ""}, {"skills": [entry]})
        steps = [
            {"method": "skills/list"},
            {"method": "skills/list", "bind": {"cursor": {"path": [0, "nextCursor"]}}},
        ]
        batch = (await self.cli("batch", "pages", "--json", json.dumps(steps)))[0]
        self.assertEqual(batch["items"][1]["result"]["skills"], [entry])
        last = json.loads((self.root / "requests.jsonl").read_text().splitlines()[-1])
        self.assertEqual(last["params"]["cursor"], "")

    async def test_cli_batch_binds_session_token_and_pagination_cursor(self):
        steps = [
            {"tool": "initial_instructions"},
            {
                "tool": "activate_project",
                "arguments": {"project": "other-project"},
                "bind": {
                    "session": {
                        "path": [0, "content", 0, "text"],
                        "between": ["Your Serena session id is `", "`"],
                    }
                },
            },
            {"method": "tools/list"},
            {"method": "tools/list", "bind": {"cursor": {"path": [2, "nextCursor"]}}},
            {"tool": "state"},
        ]
        reply = (
            await self.cli(
                "batch", "fixture", "--stdin", stdin=json.dumps(steps).encode()
            )
        )[0]
        self.assertTrue(reply["ok"], reply)
        items = reply["items"]
        self.assertNotIn("nextCursor", items[3]["result"])
        self.assertIn("state", [tool["name"] for tool in items[3]["result"]["tools"]])
        state = items[4]["result"]["structuredContent"]["value"]
        self.assertEqual(state["project"], "other-project")
        self.assertEqual(len(self.marker.read_text().splitlines()), 1)

    async def test_cli_json_inputs_and_session_reuse_across_processes(self):
        obsolete = {
            "allowed_tools": [],
            "env": {"OBSOLETE_VARIABLE": "old-value"},
            "env_vars": ["LEGACY_VARIABLE"],
        }
        legacy_config = {**self.config.model_dump(mode="json"), **obsolete}
        added = (
            await self.cli(
                "registry",
                "add",
                "cli",
                "--stdin",
                stdin=json.dumps(legacy_config).encode(),
            )
        )[0]
        self.assertTrue(added["ok"])
        self.assertEqual(self.registry.list(), ["cli", "fixture"])
        registry_data = json.loads(self.registry.path.read_text(encoding="utf-8"))
        cli_config = registry_data["servers"]["cli"]["config"]
        self.assertFalse(cli_config.keys() & obsolete.keys())
        cli_config.update(obsolete)
        self.registry.path.write_text(json.dumps(registry_data), encoding="utf-8")
        response = (
            await self.cli(
                "call",
                "cli",
                "echo",
                "--arg",
                "label",
                "CLI",
            )
        )[0]
        self.assertEqual(response["result"]["structuredContent"]["value"], "CLI")
        registered = (await self.cli("registry", "get", "cli"))[0]["result"]["config"]
        self.assertFalse(registered.keys() & obsolete.keys())
        opened = (await self.cli("session", "open", "fixture"))[0]["result"]
        token = opened["session_id"]

        async def close_if_open():
            try:
                await self.cli("session", "close", token)
            except AssertionError:
                pass

        self.addAsyncCleanup(close_if_open)
        self.assertEqual(
            (await self.cli("session", "status", token))[0]["result"]["session_id"],
            token,
        )
        values = []
        for _ in range(2):
            response = (
                await self.cli(
                    "session",
                    "request",
                    token,
                    "tools/call",
                    "--json",
                    '{"name":"state"}',
                )
            )[0]
            values.append(response["result"]["structuredContent"]["value"])
        self.assertEqual(values[0]["pid"], values[1]["pid"])
        self.assertEqual([value["calls"] for value in values], [1, 2])
        await self.cli("session", "close", token)
        with self.assertRaises(ProcessLookupError):
            os.kill(values[0]["pid"], 0)

    async def test_cli_forwards_named_environment_to_calls_and_sessions(self):
        variable = "MCP_CLIENT_SESSION_FIXTURE"
        options = ("--pass-env", "OPENAI_API_KEY", "--pass-env", "OPENAI_BASE_URL")
        with edit_registry(self.registry.path) as data:
            data.default_pass_env = [variable]
        self.registry.update(
            "fixture", self.config.model_copy(update={"pass_env": ["OPENAI_BASE_URL"]})
        )
        environment = {
            variable: "at-open",
            "OPENAI_API_KEY": "test-key",
            "OPENAI_BASE_URL": "https://example.test",
        }
        with patch.dict(os.environ, environment):
            one_shot = (await self.cli("call", "fixture", "state", *options))[0][
                "result"
            ]
            opened = (await self.cli("session", "open", "fixture", *options))[0][
                "result"
            ]
            session_id = opened["session_id"]
            try:
                os.environ[variable] = "after-open"
                batch = (
                    await self.cli(
                        "batch",
                        "fixture",
                        "--json",
                        '[{"tool":"state"}]',
                    )
                )[0]["items"][0]["result"]
                session = (
                    await self.cli("call", "fixture", "state", "--session", session_id)
                )[0]["result"]
            finally:
                await self.cli("session", "close", session_id)
        for reply, value, has_key in (
            (one_shot, "at-open", True),
            (batch, "after-open", False),
            (session, "at-open", True),
        ):
            state = reply["structuredContent"]["value"]
            self.assertEqual(state["environment"], value)
            self.assertEqual(state["has_key"], has_key)
            self.assertTrue(state["has_url"])
        self.assertEqual(
            self.registry.get("fixture").config.pass_env, ["OPENAI_BASE_URL"]
        )
        saved = self.registry.path.read_text(encoding="utf-8")
        self.assertEqual(json.loads(saved)["default_pass_env"], [variable])
        for value in environment.values():
            self.assertNotIn(value, saved)
        self.assertEqual(len(self.marker.read_text().splitlines()), 3)

    async def test_registered_server_can_skip_default_environment(self):
        variable = "MCP_CLIENT_SESSION_FIXTURE"
        with edit_registry(self.registry.path) as data:
            data.default_pass_env = [variable, "OPENAI_BASE_URL"]
        config = self.config.model_dump(mode="json")
        config.update(no_default_pass_env=True, pass_env=["OPENAI_BASE_URL"])
        await self.cli("registry", "add", "isolated", "--json", json.dumps(config))

        with patch.dict(
            os.environ,
            {
                variable: "global",
                "OPENAI_BASE_URL": "https://example.test",
                "OPENAI_API_KEY": "test-key",
            },
        ):
            regular = (await self.cli("call", "fixture", "state"))[0]["result"]
            isolated = (
                await self.cli(
                    "call", "isolated", "state", "--pass-env", "OPENAI_API_KEY"
                )
            )[0]["result"]
            self.assertEqual(
                regular["structuredContent"]["value"]["environment"], "global"
            )
            state = isolated["structuredContent"]["value"]
            self.assertIsNone(state["environment"])
            self.assertTrue(state["has_url"])
            self.assertTrue(state["has_key"])

            config["pass_env"] = []
            await self.cli(
                "registry", "update", "isolated", "--json", json.dumps(config)
            )
            empty = await execute(
                self.registry, "isolated", "tools/call", {"name": "state"}
            )
            state = empty["structuredContent"]["value"]
            self.assertIsNone(state["environment"])
            self.assertFalse(state["has_url"])
            self.assertFalse(state["has_key"])

        config["no_default_pass_env"] = "false"
        reply = await self.cli(
            "registry", "update", "isolated", "--json", json.dumps(config), expected=2
        )
        self.assertEqual(reply[0]["error"]["code"], "invalid_config")

    async def test_direct_launch_uses_defaults_from_selected_registry(self):
        path = self.root / "direct.json"
        variable = "MCP_CLIENT_SESSION_FIXTURE"
        with patch.dict(os.environ, {variable: "from-defaults"}):
            for names, expected in (([variable], "from-defaults"), ([], None)):
                path.write_text(json.dumps({"default_pass_env": names}))
                reply = await self.cli(
                    "call",
                    sys.executable,
                    "state",
                    "--server-args",
                    json.dumps(self.config.args),
                    registry_path=path,
                )
                state = reply[0]["result"]["structuredContent"]["value"]
                self.assertEqual(state["environment"], expected)
        self.assertEqual(json.loads(path.read_text()), {"default_pass_env": []})

    async def test_pass_env_rejects_assignments_and_session_overrides(self):
        assignment = "TOKEN=private-value"
        config = {"command": sys.executable, "pass_env": [assignment]}
        invalid = await self.cli(
            "registry", "add", "invalid", "--json", json.dumps(config), expected=2
        )
        self.assertEqual(invalid[0]["error"]["code"], "invalid_config")
        self.assertNotIn(assignment, str(invalid))
        for options in (
            ("--pass-env", assignment),
            ("--session", "existing", "--pass-env", "TOKEN"),
        ):
            reply = await self.cli(
                "request", "fixture", "tools/list", *options, expected=2
            )
            self.assertEqual(reply[0]["error"]["code"], "invalid_arguments")
            self.assertNotIn(assignment, str(reply))
        self.registry.path.write_text(json.dumps({"default_pass_env": [assignment]}))
        reply = await self.cli("call", "fixture", "state", expected=1)
        self.assertEqual(reply[0]["error"]["code"], "registry_error")
        self.assertNotIn(assignment, str(reply))
        self.assertFalse(self.marker.exists())

    async def test_cli_request_reuses_project_state_and_cursor_in_explicit_session(
        self,
    ):
        self.registry.update(
            "fixture", self.config.model_copy(update={"mode": "legacy"})
        )
        opened = (await self.cli("session", "open", "fixture"))[0]
        session_id = opened["result"]["session_id"]
        session_option = ("--session", session_id)

        async def request(method, params):
            response = await self.cli(
                "request",
                "fixture",
                method,
                *session_option,
                "--json",
                json.dumps(params),
            )
            return response[0]["result"]

        try:
            instructions = await request("tools/call", {"name": "initial_instructions"})
            activated = await request(
                "tools/call",
                {
                    "name": "activate_project",
                    "arguments": {
                        "project": "other-project",
                        "session": instructions["structuredContent"]["value"],
                    },
                },
            )
            self.assertEqual(activated["structuredContent"]["value"], "other-project")
            page = await request("tools/list", {})
            following = await request("tools/list", {"cursor": page["nextCursor"]})
            self.assertIn("state", [tool["name"] for tool in following["tools"]])
            observed = (await self.cli("call", "fixture", "state", *session_option))[0][
                "result"
            ]
            self.assertEqual(
                observed["structuredContent"]["value"]["project"], "other-project"
            )

            other_registry = Registry(self.root / "other-servers.json")
            other_registry.add("fixture", self.config)
            self.registry.add("other-server", self.config)
            for server, registry_path in (
                ("other-server", self.registry.path),
                ("fixture", other_registry.path),
            ):
                mismatch = await self.cli(
                    "request",
                    server,
                    "tools/list",
                    *session_option,
                    registry_path=registry_path,
                    expected=1,
                )
                self.assertEqual(
                    mismatch[0]["error"]["code"], "session_target_mismatch"
                )
            self.assertEqual(len(self.marker.read_text().splitlines()), 1)
        finally:
            await self.cli("session", "close", session_id)

        closed = await self.cli(
            "request", "fixture", "tools/list", *session_option, expected=1
        )
        self.assertEqual(closed[0]["error"]["code"], "session_unavailable")
        self.assertEqual(len(self.marker.read_text().splitlines()), 1)
