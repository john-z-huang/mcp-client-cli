"""Parse command-line input and JSON sources into client commands."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Never

from mcp_client_protocol_impl import ClientError
from mcp_client_protocol_wrap import commands


@dataclass(frozen=True)
class ParsedArgs:
    command: commands.Command
    registry: Path | None
    events: bool


def _server_args(value: str) -> list[str]:
    try:
        items = json.loads(value)
    except (ValueError, RecursionError):
        raise argparse.ArgumentTypeError("Invalid server arguments") from None
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise argparse.ArgumentTypeError("Expected a JSON array of strings")
    return items


class _Parser(argparse.ArgumentParser):
    @property
    def version(self) -> str:
        from importlib.metadata import distribution

        package = distribution(self.prog)
        info = package.metadata
        commit = (package.read_text("extra_metadata/GIT_COMMIT") or "unknown").strip()
        return f"{self.prog} {info['Version']}\n{info['Summary']}\nGit commit {commit}"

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
        type=_server_args,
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
        prog="mcp-client-cli",
        description="Call registered MCP servers or run local MCP executables over STDIO",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--version",
        action="version",
        help="show program description, version and Git commit, then exit",
    )
    parser.add_argument("--registry", type=Path, help="use this server registry file")
    parser.add_argument(
        "--events",
        action="store_true",
        help="emit progress and the final result as JSON Lines",
    )
    groups = parser.add_subparsers(dest="group", required=True)

    registry = groups.add_parser(
        "registry", help="manage local server configurations"
    ).add_subparsers(dest="action", required=True)
    registry.add_parser("list")
    for action in ("add", "update", "get", "remove"):
        command = registry.add_parser(action)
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


def _launch(args: argparse.Namespace) -> commands.Launch:
    return {
        "server": args.server,
        "server_args": args.server_args,
        "mode": args.mode,
        "pass_env": args.pass_env,
    }


def _target(args: argparse.Namespace) -> commands.Launch | commands.SessionTarget:
    if args.session_id is None:
        return _launch(args)
    if args.server_args is not None or args.mode is not None:
        raise ClientError(
            "invalid_arguments", "Set server launch options at session open"
        )
    return commands.SessionTarget(args.session_id, args.server)


def _command(args: argparse.Namespace) -> commands.Command:
    if args.group == "registry":
        if args.action == "list":
            return commands.RegistryCommand("list")
        config = _read_json(args) if args.action in {"add", "update"} else None
        return commands.RegistryCommand(args.action, args.server, config)
    if args.group == "server":
        return commands.ServerInfo(_launch(args))
    if args.group == "call":
        return commands.Request.for_tool(_target(args), args.tool, _params(args))
    if args.group == "request":
        return commands.Request(_target(args), args.method, _params(args))
    if args.group == "batch":
        return commands.Batch(_launch(args), _read_json(args))
    if args.action == "open":
        return commands.OpenSession(_launch(args))
    if args.action == "request":
        return commands.Request(
            commands.SessionTarget(args.session_id), args.method, _params(args)
        )
    payload = _params(args) if args.action == "respond" else None
    return commands.SessionControl(args.session_id, args.action, payload)


def parse_args(argv: list[str] | None = None) -> ParsedArgs:
    args = _parser().parse_args(argv)
    return ParsedArgs(_command(args), args.registry, args.events)
