"""Connection settings and callbacks shared by STDIO clients."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

ProtocolMode = Literal["auto", "legacy"]
EventHandler = Callable[[dict[str, Any]], Awaitable[None]]
InputHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True, kw_only=True)
class ClientOptions:
    """Negotiation and interactive capabilities for a single connection."""

    mode: ProtocolMode = "auto"
    elicitation: bool = False
    sampling: bool = False
    roots: tuple[Path, ...] = ()
    tasks: bool = False
    input_timeout: float = 60
