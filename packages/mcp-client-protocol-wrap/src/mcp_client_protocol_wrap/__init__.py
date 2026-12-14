"""Standalone client for registered servers and local MCP executables."""

from mcp_client_protocol_impl import ClientError

from .api import Session, execute, execute_batch, open_session
from .registry import Registry, ServerConfig
from .skills import resolve_skill_uri

__all__ = [
    "ClientError",
    "Registry",
    "ServerConfig",
    "Session",
    "execute",
    "execute_batch",
    "open_session",
    "resolve_skill_uri",
]
