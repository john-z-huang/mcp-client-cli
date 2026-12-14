"""Async STDIO MCP protocol client, independent of the local server registry."""

from typing import TYPE_CHECKING

from .errors import ClientError
from .transport import ClientOptions, EventHandler, InputHandler, ProtocolMode

if TYPE_CHECKING:
    from .protocol import ProtocolConnection, StdioParameters, connect


def __getattr__(name: str):
    # Importing ClientError for CLI parsing or registry commands needs no SDK.
    if name in {"ProtocolConnection", "StdioParameters", "connect"}:
        from . import protocol

        return getattr(protocol, name)
    raise AttributeError(name)


__all__ = [
    "ClientError",
    "ClientOptions",
    "EventHandler",
    "InputHandler",
    "ProtocolConnection",
    "ProtocolMode",
    "StdioParameters",
    "connect",
]
