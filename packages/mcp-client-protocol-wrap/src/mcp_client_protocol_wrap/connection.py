"""Local requests and per-connection tool discovery over the protocol client."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from mcp_client_protocol_impl import (
    ClientError,
    ClientOptions,
    EventHandler,
    InputHandler,
    ProtocolConnection,
    connect as connect_protocol,
)

from .process import managed_stdio
from .registry import ServerConfig


class ClientConnection:
    def __init__(self, protocol: ProtocolConnection, known_tools: set[str]) -> None:
        self._protocol = protocol
        self._known_tools = known_tools

    async def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        match method:
            case "server/info":
                if params:
                    raise ClientError(
                        "invalid_params", "This method takes no parameters"
                    )
                return self._server_info()
            case "tools/list":
                return await self._list_tools(params)
            case "tools/schema":
                if params.keys() - {"name"}:
                    raise ClientError("invalid_params", "Unexpected request parameter")
                return await self._tool_schema(
                    self._protocol.validate_tool_call(params)
                )
            case "tools/call":
                name = self._protocol.validate_tool_call(params)
                if name not in self._known_tools:
                    await self._tool_schema(name)
        return await self._protocol.request(method, params)

    def _server_info(self) -> dict[str, Any]:
        protocol = self._protocol
        info: dict[str, Any] = {
            "protocolVersion": protocol.protocol_version,
            "capabilities": protocol.server_capabilities,
        }
        if (server := protocol.server_info) is not None:
            info["serverInfo"] = server
        if protocol.instructions is not None:
            info["instructions"] = protocol.instructions
        return info

    async def _list_tools(self, params: dict[str, Any]) -> dict[str, Any]:
        page = await self._protocol.request("tools/list", params)
        if params.get("cursor") is None and page.get("nextCursor") is None:
            self._known_tools.clear()
        self._known_tools.update(tool["name"] for tool in page["tools"])
        return page

    async def _tool_schema(self, name: str) -> dict[str, Any]:
        params: dict[str, Any] = {}
        seen: set[str] = set()
        while True:
            page = await self._list_tools(params)
            for tool in page["tools"]:
                if tool["name"] == name:
                    return tool
            cursor = page.get("nextCursor")
            if cursor is None:
                raise ClientError(
                    "tool_not_found", "Tool is absent from the server catalog"
                )
            if cursor in seen:
                raise ClientError(
                    "protocol_error", "Server repeated a pagination cursor"
                )
            seen.add(cursor)
            params = {"cursor": cursor}


@asynccontextmanager
async def connect(
    config: ServerConfig,
    on_event: EventHandler | None = None,
    on_input: InputHandler | None = None,
) -> AsyncGenerator[ClientConnection, None]:
    """Adapt a launch snapshot to one supervised protocol connection."""
    options = ClientOptions(
        mode=config.mode,
        elicitation=config.elicitation,
        sampling=config.sampling,
        roots=tuple(config.roots),
        tasks=config.tasks,
        input_timeout=config.input_timeout,
    )
    known_tools: set[str] = set()
    async with connect_protocol(
        managed_stdio(config),
        options=options,
        on_event=on_event,
        on_input=on_input,
        on_tools_changed=known_tools.clear,
    ) as protocol:
        yield ClientConnection(protocol, known_tools)
