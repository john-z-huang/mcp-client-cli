from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp_client_cli import (
    ClientError,
    Registry,
    ServerConfig,
    execute,
    execute_batch,
    open_session,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "mcp_client_stdio.py"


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

    async def cli(self, *args, expected=0, stdin=None, registry_path=None):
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
        return [json.loads(line) for line in stdout.splitlines()]

    def test_registry_uses_project_directory_and_respects_overrides(self):
        relative = Path("mcp-client-cli/mcp-servers.json")
        with patch.dict(os.environ, HOME=str(self.root), XDG_CONFIG_HOME=""):
            Registry().add("local", self.config)
            self.assertEqual(
                Registry(self.root / ".config" / relative).list(), ["local"]
            )
            os.environ["XDG_CONFIG_HOME"] = str(self.root / "xdg")
            self.assertEqual(Registry().path, self.root / "xdg" / relative)
            self.assertEqual(Registry(self.registry.path).list(), ["fixture"])

    def test_registry_omits_defaults_on_add_update_and_remove(self):
        registry = Registry(self.root / "compact.json")
        minimal = {"command": sys.executable}
        defaults = ServerConfig(command=sys.executable, mode="auto", args=[], cwd=None)
        added = registry.add("local", defaults)
        saved = json.loads(registry.path.read_text())
        self.assertEqual(saved["servers"]["local"]["config"], minimal)
        self.assertNotIn("default_pass_env", saved)

        custom = ServerConfig(
            command=sys.executable, mode="legacy", no_default_pass_env=True
        )
        registry.update("local", custom)
        expected = {
            "identity": added.identity,
            "config": {**minimal, "mode": "legacy", "no_default_pass_env": True},
        }
        self.assertEqual(
            json.loads(registry.path.read_text())["servers"]["local"], expected
        )
        self.assertEqual(registry.get("local").config, custom)

        # Removing another server also compacts untouched entries from older files.
        registry.add("temporary", defaults)
        saved = json.loads(registry.path.read_text())
        saved["servers"]["local"]["config"] = custom.model_dump(mode="json")
        saved["default_pass_env"] = ["HTTP_PROXY"]
        registry.path.write_text(json.dumps(saved))
        registry.remove("temporary")
        self.assertEqual(
            json.loads(registry.path.read_text())["servers"], {"local": expected}
        )
        registry.remove("local")
        self.assertEqual(
            json.loads(registry.path.read_text()),
            {
                "version": 1,
                "default_pass_env": ["HTTP_PROXY"],
                "servers": {},
            },
        )

    async def test_server_info_does_not_discover_or_call_tools(self):
        with (
            patch("mcp_client_cli.protocol.Client.list_tools") as listing,
            patch("mcp_client_cli.protocol.Client.call_tool") as calling,
        ):
            info = await execute(self.registry, "fixture", "server/info")
            self.assertIn("tools", info["capabilities"])
            listing.assert_not_called()
            calling.assert_not_called()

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

    async def test_standard_methods_on_both_versions_and_pagination(self):
        self.registry.add(
            "legacy",
            self.config.model_copy(
                update={"args": [*self.config.args, "--legacy-only"]}
            ),
        )
        for name, version in (("fixture", "2026-07-28"), ("legacy", "2025-11-25")):
            async with open_session(self.registry, name) as session:
                info = await session.request("server/info")
                self.assertEqual(info["protocolVersion"], version)
                listing = await session.request("tools/list")
                self.assertTrue(listing["nextCursor"])
                schema = await session.request("tools/schema", {"name": "state"})
                self.assertEqual(schema["inputSchema"]["type"], "object")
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
                if name == "legacy":
                    await session.request("ping")
                    await session.request(
                        "resources/subscribe", {"uri": "fixture://entry"}
                    )
                    await session.request(
                        "resources/unsubscribe", {"uri": "fixture://entry"}
                    )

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

    async def test_input_callback_in_legacy_and_modern_protocols(self):
        for mode in ("legacy", "auto"):
            self.registry.update(
                "fixture",
                self.config.model_copy(
                    update={
                        "mode": mode,
                        "elicitation": True,
                        "sampling": True,
                        "roots": [self.root],
                    }
                ),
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

            async with open_session(
                self.registry, "fixture", on_input=reply
            ) as session:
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
        data = json.loads(self.registry.path.read_text())
        data["default_pass_env"] = [variable]
        self.registry.path.write_text(json.dumps(data))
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
        data = json.loads(self.registry.path.read_text())
        data["default_pass_env"] = [variable, "OPENAI_BASE_URL"]
        self.registry.path.write_text(json.dumps(data))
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
