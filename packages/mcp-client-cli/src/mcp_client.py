"""Compatibility imports for the original public MCP client API."""

from mcp_client_cli import (
    ClientError as ClientError,
    Registry as Registry,
    ServerConfig as ServerConfig,
    Session as Session,
    execute as execute,
    execute_batch as execute_batch,
    open_session as open_session,
    resolve_skill_uri as resolve_skill_uri,
)
