"""JSON command-line entry point for the MCP client."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

from mcp_client_protocol_impl import ClientError
from mcp_client_protocol_wrap import commands

from .arguments import parse_args


def _emit(record: dict[str, Any]) -> None:
    line = json.dumps({"schema_version": 1, **record}, ensure_ascii=False)
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:
        print(line, flush=True)
        return
    buffer.write((line + "\n").encode("utf-8", errors="backslashreplace"))
    buffer.flush()


async def _event(event: dict[str, Any]) -> None:
    _emit({"type": "event", "event": event})


def main(argv: list[str] | None = None) -> int:
    sdk_logger = logging.getLogger("mcp")
    previous_level = sdk_logger.level
    sdk_logger.setLevel(logging.CRITICAL + 1)
    try:
        args = parse_args(argv)
        reply = asyncio.run(
            commands.run_command(
                args.command,
                registry_path=args.registry,
                on_event=_event if args.events else None,
            )
        )
    except ClientError as error:
        _emit({"type": "result", "ok": False, "error": error.as_dict()})
        return (
            2
            if error.code
            in {
                "invalid_arguments",
                "invalid_json",
                "invalid_config",
                "invalid_request",
            }
            else 1
        )
    except KeyboardInterrupt:
        error = ClientError("cancelled", "The command was cancelled")
        _emit({"type": "result", "ok": False, "error": error.as_dict()})
        return 130
    finally:
        sdk_logger.setLevel(previous_level)
    _emit({"type": "result", **reply})
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
