"""Translate private configuration errors to the public client error contract."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import mcp_servers_config as config
from mcp_client_protocol_impl import ClientError
from mcp_servers_config import (
    ProtocolMode as ProtocolMode,
    RegisteredServer as RegisteredServer,
    RegistryData,
    ServerConfig,
    default_registry_path as default_registry_path,
    resolve_registry_path as resolve_registry_path,
)


@contextmanager
def _client_errors() -> Generator[None, None, None]:
    try:
        yield
    except config.ConfigError as error:
        raise ClientError(error.code, str(error)) from None


def read_registry(path: Path) -> RegistryData:
    with _client_errors():
        return config.read_registry(path)


@contextmanager
def edit_registry(path: Path) -> Generator[RegistryData, None, None]:
    with _client_errors(), config.edit_registry(path) as data:
        yield data


def validate_pass_env(names: list[str] | None) -> list[str]:
    with _client_errors():
        return config.validate_pass_env(names)


def parse_server_config(value: Any) -> ServerConfig:
    with _client_errors():
        return ServerConfig.from_input(value)
