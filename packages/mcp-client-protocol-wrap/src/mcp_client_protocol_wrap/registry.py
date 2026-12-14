"""Manage registered services and resolve local MCP launch targets."""

from __future__ import annotations

import builtins
import os
import re
import shutil
from pathlib import Path
from typing import Literal
from uuid import uuid4

from mcp_client_protocol_impl import ClientError
from pydantic import ValidationError

from .registry_file import (
    ProtocolMode,
    RegisteredServer,
    ServerConfig,
    default_registry_path as default_registry_path,
    edit_registry,
    read_registry,
    resolve_registry_path,
    validate_pass_env as validate_pass_env,
)


def _check_name(name: str) -> None:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name) is None:
        raise ClientError("invalid_server", "Invalid server identifier")


class Registry:
    """Manage server registrations and resolve launch targets from fresh snapshots."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = resolve_registry_path(path)

    def list(self) -> builtins.list[str]:
        return sorted(read_registry(self.path).servers)

    def get(self, name: str) -> RegisteredServer:
        _check_name(name)
        try:
            return read_registry(self.path).servers[name]
        except KeyError:
            raise ClientError("server_not_found", "Server is not registered") from None

    def resolve(
        self,
        server: str,
        *,
        server_args: builtins.list[str] | None = None,
        mode: ProtocolMode | None = None,
    ) -> RegisteredServer | ServerConfig:
        """Apply the registry's environment defaults to a launch snapshot."""
        if not server or "\0" in server:
            raise ClientError("invalid_server", "Invalid server name or path")
        data = read_registry(self.path)
        if "/" not in server:
            registered = data.servers.get(server)
            if registered is not None:
                if server_args is not None or mode is not None:
                    raise ClientError(
                        "invalid_arguments",
                        "Use an executable path to override a registered name",
                    )
                return registered.model_copy(
                    update={"config": data.for_launch(registered.config)}
                )

        command = shutil.which(os.path.expanduser(server))
        if command is None:
            raise ClientError(
                "server_not_found", "No registered server or local executable found"
            )
        try:
            # Preserve the executable symlink, e.g. a virtual environment's Python.
            config = ServerConfig(
                command=str(Path(command).absolute()),
                args=server_args if server_args is not None else [],
                mode=mode if mode is not None else "auto",
            )
        except ValidationError:
            raise ClientError(
                "invalid_arguments", "Invalid server launch options"
            ) from None
        return data.for_launch(config)

    def add(self, name: str, config: ServerConfig) -> RegisteredServer:
        return self._mutate("add", name, config)

    def update(self, name: str, config: ServerConfig) -> RegisteredServer:
        return self._mutate("update", name, config)

    def remove(self, name: str) -> None:
        self._mutate("remove", name, None)

    def _mutate(
        self,
        action: Literal["add", "update", "remove"],
        name: str,
        config: ServerConfig | None,
    ) -> RegisteredServer:
        _check_name(name)
        with edit_registry(self.path) as data:
            previous = data.servers.get(name)
            if action == "add" and previous is not None:
                raise ClientError("server_exists", "Server is already registered")
            if action != "add" and previous is None:
                raise ClientError("server_not_found", "Server is not registered")
            if config is None:
                saved = data.servers.pop(name)
            else:
                saved = RegisteredServer(
                    identity=previous.identity if previous is not None else uuid4().hex,
                    config=config,
                )
                data.servers[name] = saved
            return saved
