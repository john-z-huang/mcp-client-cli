"""Execute parsed client commands without depending on a terminal or argument parser."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NotRequired, TypedDict

from mcp_client_protocol_impl import EventHandler

from .api import execute, execute_batch, request_outcome
from .registry import ProtocolMode, Registry
from .registry_file import parse_server_config
from .worker import open_worker, worker_request


class Launch(TypedDict):
    server: str
    server_args: NotRequired[list[str] | None]
    mode: NotRequired[ProtocolMode | None]
    pass_env: NotRequired[list[str] | None]


@dataclass(frozen=True)
class SessionTarget:
    session_id: str
    server: str | None = None


@dataclass(frozen=True)
class RegistryCommand:
    action: Literal["list", "get", "add", "update", "remove"]
    server: str = ""
    config: object = None


@dataclass(frozen=True)
class ServerInfo:
    launch: Launch


@dataclass(frozen=True)
class Request:
    target: Launch | SessionTarget
    method: str
    params: dict[str, Any]

    @classmethod
    def for_tool(
        cls,
        target: Launch | SessionTarget,
        tool: str,
        arguments: dict[str, Any],
    ) -> Request:
        return cls(target, "tools/call", {"name": tool, "arguments": arguments})


@dataclass(frozen=True)
class Batch:
    launch: Launch
    steps: list[dict[str, Any]]


@dataclass(frozen=True)
class OpenSession:
    launch: Launch
    goals: list[str] | None = None


@dataclass(frozen=True)
class SessionControl:
    session_id: str
    action: Literal["status", "respond", "cancel", "close", "chain"]
    payload: dict[str, Any] | None = None


Command = RegistryCommand | ServerInfo | Request | Batch | OpenSession | SessionControl


def _registry_command(registry: Registry, command: RegistryCommand) -> dict[str, Any]:
    if command.action == "list":
        return {"servers": registry.list()}
    server = command.server
    if command.action == "get":
        config = registry.get(server).config
        return {"server": server, "config": config.model_dump(mode="json")}
    if command.action == "remove":
        registry.remove(server)
    elif command.action == "add":
        registry.add(server, parse_server_config(command.config))
    else:
        registry.update(server, parse_server_config(command.config))
    return {"server": server}


async def _request(
    registry: Registry,
    command: Request,
    on_event: EventHandler | None,
    progress: dict[str, Any],
) -> dict[str, Any]:
    target = command.target
    if not isinstance(target, SessionTarget):
        return await execute(
            registry,
            method=command.method,
            params=command.params,
            on_event=on_event,
            **target,
        )
    payload = {"method": command.method, "params": command.params}
    action = "request"
    if target.server is not None:
        action = "request_for"
        payload.update(server=target.server, registry=str(registry.path))
    return await worker_request(
        target.session_id, action, payload, on_event=on_event, progress=progress
    )


async def run_command(
    command: Command,
    *,
    registry_path: str | Path | None = None,
    on_event: EventHandler | None = None,
) -> dict[str, Any]:
    """Run one command and return its result, forwarding events as they arrive."""
    registry = Registry(registry_path)
    match command:
        case RegistryCommand():
            result = _registry_command(registry, command)
        case ServerInfo():
            result = await execute(registry, method="server/info", **command.launch)
        case Request():
            progress: dict[str, Any] = {}
            raw = await _request(registry, command, on_event, progress)
            return {**progress, **request_outcome(command.method, raw)}
        case Batch():
            return await execute_batch(
                registry, requests=command.steps, on_event=on_event, **command.launch
            )
        case OpenSession():
            result = await open_worker(registry, goals=command.goals, **command.launch)
            if command.launch["server"] == "serena" and not command.goals:
                result["chain_hint"] = (
                    "For a multi-stage analysis use chain add ID GOAL [GOAL ...] before querying symbols."
                )
        case SessionControl():
            result = await worker_request(
                command.session_id, command.action, command.payload
            )
            if (
                command.action == "chain"
                and command.payload
                and command.payload.get("op") == "check"
                and not result["complete"]
            ):
                return {
                    "ok": False,
                    "error": {
                        "code": "chain_incomplete",
                        "message": "Resolve pending goals and review blocked goals.",
                    },
                    "result": result,
                }
    return {"ok": True, "result": result}
