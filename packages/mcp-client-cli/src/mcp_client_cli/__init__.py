"""Keep the original Python API available alongside the command-line entry point."""

from mcp_client_protocol_impl import ClientError
from mcp_client_protocol_wrap import (
    Registry,
    ServerConfig,
    Session,
    execute,
    execute_batch,
    open_session,
    resolve_skill_uri,
)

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
