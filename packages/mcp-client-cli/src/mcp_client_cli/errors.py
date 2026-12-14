"""Errors shared by the MCP client and its configuration layer."""

from __future__ import annotations

from typing import Any


class ClientError(Exception):
    """A stable client error safe to present without a traceback."""

    def __init__(
        self,
        code: str,
        message: str | None = None,
        *,
        rpc_code: int | None = None,
        outcome_unknown: bool = False,
    ) -> None:
        self.code = code
        self.rpc_code = rpc_code
        self.outcome_unknown = outcome_unknown
        super().__init__(message or code)

    def as_dict(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": str(self)}
        if self.rpc_code is not None:
            error["rpc_code"] = self.rpc_code
        if self.outcome_unknown:
            error["outcome_unknown"] = True
        return error
