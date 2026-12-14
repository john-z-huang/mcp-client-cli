"""Standalone JSON command-line interface for the MCP client."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any, Never

from pydantic import TypeAdapter, ValidationError

from .api import EventHandler, execute, execute_batch, request_outcome
from .registry import ClientError, Registry, ServerConfig

_SERVER_ARGS = TypeAdapter(list[str])


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Never:
        raise ClientError("invalid_arguments", "Invalid CLI arguments. See --help.")


def _json_options(
    parser: argparse.ArgumentParser, *, string_arguments: bool = False
) -> None:
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--json", help="read JSON from a command argument")
    source.add_argument("--file", type=Path, help="read JSON from a UTF-8 file")
    source.add_argument("--stdin", action="store_true", help="read JSON from stdin")
    if string_arguments:
        source.add_argument(
            "--arg",
            action="append",
            nargs=2,
            metavar=("NAME", "VALUE"),
            help="set a string tool argument (repeatable)",
        )


def _server_options(parser: argparse.ArgumentParser, *, reuse: bool = False) -> None:
    parser.add_argument(
        "server", help="registered ID, command on PATH, or executable path"
    )
    parser.add_argument(
        "--server-args",
        type=_SERVER_ARGS.validate_json,
        metavar="JSON",
        help="launch an unregistered executable with a JSON array of strings",
    )
    parser.add_argument(
        "--mode",
        choices=("auto", "legacy"),
        help="protocol mode for an unregistered executable (default: auto)",
    )
    options = parser.add_mutually_exclusive_group() if reuse else parser
    options.add_argument(
        "--pass-env",
        action="append",
        metavar="NAME",
        help="forward an environment variable by name at startup (repeatable)",
    )
    if reuse:
        options.add_argument(
            "--session",
            dest="session_id",
            metavar="ID",
            help="reuse a session opened for this server",
        )


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="mcp_client_cli",
        description="Call registered MCP servers or run local MCP executables over STDIO",
    )
    parser.add_argument("--registry", type=Path, help="use this server registry file")
    parser.add_argument(
        "--events",
        action="store_true",
        help="emit progress and the final result as JSON Lines",
    )
    groups = parser.add_subparsers(dest="group", required=True)

    commands = groups.add_parser(
        "registry", help="manage local server configurations"
    ).add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    for action in ("add", "update", "get", "remove"):
        command = commands.add_parser(action)
        command.add_argument("server")
        if action in {"add", "update"}:
            _json_options(command)

    server = groups.add_parser("server", help="inspect a server")
    _server_options(
        server.add_subparsers(dest="action", required=True).add_parser("info")
    )
    for group, target, summary in (
        ("request", "method", "send an MCP request"),
        ("call", "tool", "call a tool with its arguments"),
    ):
        command = groups.add_parser(group, help=summary)
        _server_options(command, reuse=True)
        command.add_argument(target)
        _json_options(command, string_arguments=group == "call")
    batch = groups.add_parser(
        "batch", help="execute method or tool steps in one connection"
    )
    _server_options(batch)
    _json_options(batch)

    sessions = groups.add_parser(
        "session", help="use a temporary cross-command session"
    ).add_subparsers(dest="action", required=True)
    _server_options(sessions.add_parser("open"))
    for action in ("status", "request", "respond", "cancel", "close"):
        command = sessions.add_parser(action)
        command.add_argument("session_id")
        if action == "request":
            command.add_argument("method")
        if action in {"request", "respond"}:
            _json_options(command)
    return parser


def _read_json(args: argparse.Namespace, default: Any = None) -> Any:
    try:
        if args.json is not None:
            return json.loads(args.json)
        if args.file is not None:
            return json.loads(args.file.read_text(encoding="utf-8"))
        if args.stdin:
            return json.load(sys.stdin)
    except (ValueError, OSError, RecursionError):
        raise ClientError("invalid_json", "Cannot read valid JSON input") from None
    return default


def _params(args: argparse.Namespace) -> dict[str, Any]:
    if args.group == "call" and args.arg is not None:
        arguments = dict(args.arg)
        if "" in arguments or len(arguments) != len(args.arg):
            raise ClientError(
                "invalid_request", "Argument names must be nonempty and unique"
            )
        return arguments
    params = _read_json(args, {})
    if not isinstance(params, dict):
        raise ClientError("invalid_request", "Request parameters must be a JSON object")
    return params


def _registry_command(args: argparse.Namespace, registry: Registry) -> dict[str, Any]:
    if args.action == "list":
        return {"servers": registry.list()}
    if args.action == "remove":
        registry.remove(args.server)
        return {"server": args.server}
    if args.action == "get":
        config = registry.get(args.server).config
        return {"server": args.server, "config": config.model_dump(mode="json")}
    try:
        config = ServerConfig.model_validate(_read_json(args))
    except ValidationError as error:
        fields = sorted(
            {
                str(item["loc"][0])
                for item in error.errors()
                if item["loc"] and item["loc"][0] in ServerConfig.model_fields
            }
        )
        detail = f" ({', '.join(fields)})" if fields else ""
        raise ClientError(
            "invalid_config", f"Invalid server configuration{detail}"
        ) from None
    if args.action == "add":
        registry.add(args.server, config)
    else:
        registry.update(args.server, config)
    return {"server": args.server}


def _emit(record: dict[str, Any]) -> None:
    print(json.dumps({"schema_version": 1, **record}, ensure_ascii=True), flush=True)


async def _event(event: dict[str, Any]) -> None:
    _emit({"type": "event", "event": event})


def _launch_options(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "server_args": args.server_args,
        "mode": args.mode,
        "pass_env": args.pass_env,
    }


async def _run(args: argparse.Namespace) -> dict[str, Any]:
    registry = Registry(args.registry)
    callback: EventHandler | None = _event if args.events else None
    if args.group == "registry":
        return {"ok": True, "result": _registry_command(args, registry)}
    if args.group == "server":
        return {
            "ok": True,
            "result": await execute(
                registry, args.server, "server/info", **_launch_options(args)
            ),
        }
    if args.group in {"request", "call"}:
        if args.session_id is not None and (
            args.server_args is not None or args.mode is not None
        ):
            raise ClientError(
                "invalid_arguments", "Set server launch options at session open"
            )
        params = _params(args)
        method = "tools/call" if args.group == "call" else args.method
        if args.group == "call":
            params = {"name": args.tool, "arguments": params}
        if args.session_id is None:
            result = await execute(
                registry,
                args.server,
                method,
                params,
                on_event=callback,
                **_launch_options(args),
            )
        else:
            from .worker import worker_request

            result = await worker_request(
                args.session_id,
                "request_for",
                {
                    "server": args.server,
                    "registry": str(registry.path),
                    "method": method,
                    "params": params,
                },
                on_event=callback,
            )
        return request_outcome(method, result)
    if args.group == "batch":
        return await execute_batch(
            registry,
            args.server,
            _read_json(args),
            on_event=callback,
            **_launch_options(args),
        )

    from .worker import open_worker, worker_request

    if args.action == "open":
        return {
            "ok": True,
            "result": await open_worker(registry, args.server, **_launch_options(args)),
        }
    if args.action == "request":
        result = await worker_request(
            args.session_id,
            "request",
            {"method": args.method, "params": _params(args)},
            on_event=callback,
        )
        return request_outcome(args.method, result)
    payload = _params(args) if args.action == "respond" else None
    return {
        "ok": True,
        "result": await worker_request(args.session_id, args.action, payload),
    }


def main(argv: list[str] | None = None) -> int:
    sdk_logger = logging.getLogger("mcp")
    previous_level = sdk_logger.level
    sdk_logger.setLevel(logging.CRITICAL + 1)
    try:
        args = _parser().parse_args(argv)
        reply = asyncio.run(_run(args))
    except ClientError as error:
        _emit({"type": "result", "ok": False, "error": error.as_dict()})
        return (
            2
            if error.code
            in {
                "invalid_arguments",
                "invalid_json",
                "invalid_config",
                "invalid_request",
            }
            else 1
        )
    except KeyboardInterrupt:
        error = ClientError("cancelled", "The command was cancelled")
        _emit({"type": "result", "ok": False, "error": error.as_dict()})
        return 130
    finally:
        sdk_logger.setLevel(previous_level)
    _emit({"type": "result", **reply})
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
