"""Translate SDK events and client input requests to asynchronous callbacks."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

import anyio
from mcp import types
from mcp.client import ClientRequestContext, IncomingMessage
from mcp.shared.subscriptions import SUBSCRIPTION_ID_META_KEY
from pydantic import BaseModel, ValidationError

from .errors import ClientError
from .transport import ClientOptions, EventHandler, InputHandler

INPUT_TIMEOUT_MESSAGE = "Client input timed out"
_Model = TypeVar("_Model", bound=BaseModel)


def wire(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json", by_alias=True, exclude_unset=True)


class Callbacks:
    def __init__(
        self,
        config: ClientOptions,
        on_event: EventHandler | None,
        on_input: InputHandler | None,
        on_tools_changed: Callable[[], None] | None,
    ) -> None:
        self.config = config
        self.on_event = on_event
        self.on_input = on_input
        self.on_tools_changed = on_tools_changed

    async def emit(self, event: dict[str, Any]) -> None:
        if (
            event.get("method") == "notifications/tools/list_changed"
            and self.on_tools_changed is not None
        ):
            self.on_tools_changed()
        if self.on_event is not None:
            await self.on_event(event)

    async def progress(
        self, progress: float, total: float | None, message: str | None
    ) -> None:
        event: dict[str, Any] = {"type": "progress", "progress": progress}
        if total is not None:
            event["total"] = total
        if message is not None:
            event["message"] = message
        await self.emit(event)

    async def notification(self, message: IncomingMessage) -> None:
        if isinstance(message, (Exception, types.ProgressNotification)):
            return
        notification = wire(message)
        if SUBSCRIPTION_ID_META_KEY not in (
            (notification.get("params") or {}).get("_meta") or {}
        ):
            await self.emit(
                {**notification, "type": "notification", "method": message.method}
            )

    async def _ask(
        self, method: str, params: BaseModel, result_model: type[_Model]
    ) -> _Model | types.ErrorData:
        if self.on_input is None:
            return types.ErrorData(
                code=types.INVALID_REQUEST, message="Client input unavailable"
            )
        try:
            with anyio.fail_after(self.config.input_timeout):
                result = await self.on_input(
                    {
                        "type": "input_required",
                        "method": method,
                        "params": wire(params),
                    }
                )
            return result_model.model_validate(result)
        except TimeoutError:
            return types.ErrorData(
                code=types.REQUEST_TIMEOUT, message=INPUT_TIMEOUT_MESSAGE
            )
        except (ClientError, ValidationError):
            return types.ErrorData(
                code=types.INVALID_PARAMS, message="Invalid client input response"
            )

    async def elicit(
        self, context: ClientRequestContext, params: types.ElicitRequestParams
    ) -> types.ElicitResult | types.ErrorData:
        result = await self._ask("elicitation/create", params, types.ElicitResult)
        if isinstance(result, types.ErrorData):
            return result
        if result.action == "accept" and isinstance(
            params, types.ElicitRequestFormParams
        ):
            from jsonschema import Draft202012Validator
            from jsonschema.exceptions import SchemaError
            from referencing import Registry
            from referencing.exceptions import Unresolvable

            validator = Draft202012Validator(
                params.requested_schema, registry=Registry()
            )
            try:
                validator.check_schema(params.requested_schema)
                if result.content is not None and validator.is_valid(result.content):
                    return result
            except (SchemaError, Unresolvable):
                pass
            return types.ErrorData(
                code=types.INVALID_PARAMS,
                message="Client input does not match the requested schema",
            )
        # The caller handles URL navigation. The response carries only the action.
        return types.ElicitResult(action=result.action)

    async def sample(
        self, context: ClientRequestContext, params: types.CreateMessageRequestParams
    ) -> types.CreateMessageResult | types.ErrorData:
        return await self._ask(
            "sampling/createMessage", params, types.CreateMessageResult
        )

    async def roots(self, context: ClientRequestContext) -> types.ListRootsResult:
        return types.ListRootsResult(
            roots=[
                types.Root.model_validate({"uri": root.as_uri(), "name": root.name})
                for root in self.config.roots
            ]
        )
