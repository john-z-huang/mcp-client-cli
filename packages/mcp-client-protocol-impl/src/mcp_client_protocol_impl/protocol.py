"""Translate the public client requests to the negotiated MCP SDK session."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any, TypeVar

import anyio
from mcp import types
from mcp.client import Client, InputRequiredRoundsExceededError
from mcp.client.stdio import StdioServerParameters as StdioParameters
from mcp.client.subscriptions import SubscriptionLost
from mcp.shared.exceptions import MCPError
from mcp.shared.subscriptions import SUBSCRIPTION_ID_META_KEY, event_to_notification
from pydantic import BaseModel, ValidationError

from . import skills
from .callbacks import INPUT_TIMEOUT_MESSAGE, Callbacks, wire
from .errors import ClientError
from .tasks import TasksExtension
from .transport import ClientOptions, EventHandler, InputHandler

LEGACY_VERSION = "2025-11-25"
MODERN_VERSION = "2026-07-28"
_VERSIONS = {LEGACY_VERSION, MODERN_VERSION}
_LIST_METHODS = {
    "tools/list": "list_tools",
    "resources/list": "list_resources",
    "resources/templates/list": "list_resource_templates",
    "prompts/list": "list_prompts",
}
_CAPABILITIES = {
    "tools/list": "tools",
    "tools/call": "tools",
    "resources/list": "resources",
    "resources/templates/list": "resources",
    "resources/read": "resources",
    "resources/subscribe": "resources",
    "resources/unsubscribe": "resources",
    "prompts/list": "prompts",
    "prompts/get": "prompts",
    "completion/complete": "completions",
    "logging/setLevel": "logging",
}
_LEGACY_METHODS = {
    "ping",
    "resources/subscribe",
    "resources/unsubscribe",
    "logging/setLevel",
}
_Model = TypeVar("_Model", bound=BaseModel)
_SESSION_ERRORS = (
    MCPError,
    SubscriptionLost,
    ValidationError,
    InputRequiredRoundsExceededError,
    anyio.BrokenResourceError,
    anyio.ClosedResourceError,
    anyio.EndOfStream,
    ExceptionGroup,
)


def _checked(model: type[_Model], params: dict[str, Any], *keys: str) -> _Model:
    if params.keys() - set(keys):
        raise ClientError("invalid_params", "Unexpected request parameter")
    try:
        return model.model_validate(params, strict=True)
    except ValidationError:
        raise ClientError("invalid_params", "Invalid request parameters") from None


def _no_params(params: dict[str, Any]) -> None:
    if params:
        raise ClientError("invalid_params", "This method takes no parameters")


def _translate(error: Exception, *, tool_call: bool = False) -> ClientError:
    if isinstance(error, ClientError):
        return error
    if isinstance(error, MCPError):
        if error.code == types.CONNECTION_CLOSED:
            return ClientError(
                "connection_lost", "MCP connection closed", outcome_unknown=tool_call
            )
        if error.code == types.REQUEST_TIMEOUT:
            code = (
                "input_timeout"
                if error.message == INPUT_TIMEOUT_MESSAGE
                else "request_timeout"
            )
            return ClientError(
                code,
                "MCP request timed out",
                rpc_code=error.code,
                outcome_unknown=tool_call,
            )
        return ClientError(
            "rpc_error", "MCP server returned a JSON-RPC error", rpc_code=error.code
        )
    if isinstance(
        error,
        (
            SubscriptionLost,
            anyio.BrokenResourceError,
            anyio.ClosedResourceError,
            anyio.EndOfStream,
        ),
    ):
        return ClientError(
            "connection_lost", "MCP connection closed", outcome_unknown=tool_call
        )
    if isinstance(error, InputRequiredRoundsExceededError):
        return ClientError(
            "input_rounds_exceeded",
            "MCP input round limit reached",
            outcome_unknown=tool_call,
        )
    if isinstance(error, ExceptionGroup):
        return _translate(error.exceptions[0], tool_call=tool_call)
    return ClientError(
        "protocol_error", "Invalid MCP response", outcome_unknown=tool_call
    )


class ProtocolConnection:
    def __init__(self, client: Client, callbacks: Callbacks) -> None:
        self._client = client
        self._callbacks = callbacks

    @property
    def protocol_version(self) -> str:
        return self._client.protocol_version

    @property
    def server_capabilities(self) -> dict[str, Any]:
        return wire(self._client.server_capabilities)

    @property
    def server_info(self) -> dict[str, Any] | None:
        info = self._client.server_info
        return wire(info) if info is not None else None

    @property
    def instructions(self) -> str | None:
        return self._client.instructions

    def validate_tool_call(self, params: dict[str, Any]) -> str:
        """Check a tool request before discovery and return its name."""
        self._require_capability("tools/call")
        return _checked(types.CallToolRequestParams, params, "name", "arguments").name

    def _require_capability(self, method: str) -> None:
        client = self._client
        if method in _LEGACY_METHODS and client.protocol_version != LEGACY_VERSION:
            raise ClientError(
                "unsupported_method", "Method is unavailable in the negotiated protocol"
            )
        capability = _CAPABILITIES.get(method)
        if (
            capability is not None
            and getattr(client.server_capabilities, capability) is None
        ):
            raise ClientError(
                "unsupported_capability",
                "Server did not declare the required capability",
            )

    async def request(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run one protocol request and preserve the wire-style result fields."""
        if (
            not isinstance(method, str)
            or not method
            or (params is not None and not isinstance(params, dict))
        ):
            raise ClientError(
                "invalid_request", "Expected a method and an object of parameters"
            )
        self._require_capability(method)
        try:
            return await self._request(method, {} if params is None else params)
        except _SESSION_ERRORS as error:
            raise _translate(error) from None

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        client = self._client
        if method in skills.METHODS:
            if client.protocol_version != MODERN_VERSION:
                raise ClientError(
                    "unsupported_method", "Skills require protocol 2026-07-28"
                )
            return wire(await skills.request(client, method, params))
        if method in _LIST_METHODS:
            page = _checked(types.PaginatedRequestParams, params, "cursor")
            return wire(
                await getattr(client, _LIST_METHODS[method])(cursor=page.cursor)
            )

        match method:
            case "ping":
                _no_params(params)
                return wire(await client.session.send_ping())
            case "tools/call":
                tool = _checked(
                    types.CallToolRequestParams, params, "name", "arguments"
                )
                progress = (
                    self._callbacks.progress
                    if self._callbacks.on_event is not None
                    else None
                )
                try:
                    return wire(
                        await client.call_tool(
                            tool.name, tool.arguments, progress_callback=progress
                        )
                    )
                except _SESSION_ERRORS as error:
                    raise _translate(error, tool_call=True) from None
            case "resources/read":
                resource = _checked(types.ReadResourceRequestParams, params, "uri")
                return wire(await client.read_resource(str(resource.uri)))
            case "resources/subscribe" | "resources/unsubscribe":
                return await self._legacy_subscription(method, params)
            case "subscriptions/listen":
                return await self._listen(params)
            case "prompts/get":
                prompt = _checked(
                    types.GetPromptRequestParams, params, "name", "arguments"
                )
                return wire(await client.get_prompt(prompt.name, prompt.arguments))
            case "completion/complete":
                completion = _checked(
                    types.CompleteRequestParams, params, "ref", "argument", "context"
                )
                request = types.CompleteRequest(params=completion)
                return wire(
                    await client.session.send_request(request, types.CompleteResult)
                )
            case "logging/setLevel":
                log = _checked(types.SetLevelRequestParams, params, "level")
                return wire(
                    await client.session.send_request(
                        types.SetLevelRequest(params=log), types.EmptyResult
                    )
                )
            case _:
                raise ClientError(
                    "unsupported_method", "Unsupported client request method"
                )

    async def _legacy_subscription(
        self, method: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        resources = self._client.server_capabilities.resources
        if resources is None or not resources.subscribe:
            raise ClientError(
                "unsupported_capability",
                "Server did not declare resource subscriptions",
            )
        resource = _checked(types.SubscribeRequestParams, params, "uri")
        request = (
            types.SubscribeRequest(params=resource)
            if method == "resources/subscribe"
            else types.UnsubscribeRequest(
                params=types.UnsubscribeRequestParams(uri=resource.uri)
            )
        )
        return wire(await self._client.session.send_request(request, types.EmptyResult))

    async def _listen(self, params: dict[str, Any]) -> dict[str, Any]:
        if self._client.protocol_version != MODERN_VERSION:
            raise ClientError(
                "unsupported_method", "Subscription streams require protocol 2026-07-28"
            )
        request = _checked(
            types.SubscriptionsListenRequestParams, params, "notifications"
        )
        filters = request.notifications
        if filters.model_extra:
            raise ClientError("invalid_params", "Unsupported subscription filter")
        async with self._client.listen(
            tools_list_changed=bool(filters.tools_list_changed),
            prompts_list_changed=bool(filters.prompts_list_changed),
            resources_list_changed=bool(filters.resources_list_changed),
            resource_subscriptions=filters.resource_subscriptions or (),
        ) as subscription:
            acknowledgement = {
                "subscriptionId": subscription.subscription_id,
                "notifications": wire(subscription.honored),
            }
            await self._callbacks.emit({"type": "subscription", **acknowledgement})
            async for event in subscription:
                meta = {SUBSCRIPTION_ID_META_KEY: subscription.subscription_id}
                notification = event_to_notification(event, meta)
                await self._callbacks.emit(
                    {
                        "type": "notification",
                        **wire(notification),
                        "method": notification.method,
                    }
                )
        return acknowledgement


@asynccontextmanager
async def connect(
    server: StdioParameters,
    *,
    options: ClientOptions = ClientOptions(),
    on_event: EventHandler | None = None,
    on_input: InputHandler | None = None,
    on_tools_changed: Callable[[], None] | None = None,
) -> AsyncGenerator[ProtocolConnection, None]:
    """Negotiate one STDIO connection for the session."""
    callbacks = Callbacks(options, on_event, on_input, on_tools_changed)
    pending: Exception | None = None
    async with AsyncExitStack() as stack:
        try:
            client = await stack.enter_async_context(
                Client(
                    server,
                    mode=options.mode,
                    cache=None,
                    message_handler=callbacks.notification,
                    elicitation_callback=callbacks.elicit
                    if options.elicitation and callbacks.on_input is not None
                    else None,
                    sampling_callback=callbacks.sample
                    if options.sampling and callbacks.on_input is not None
                    else None,
                    list_roots_callback=callbacks.roots if options.roots else None,
                    extensions=[TasksExtension(callbacks.emit)]
                    if options.tasks
                    else None,
                )
            )
        except OSError:
            raise ClientError("startup_failed", "Cannot start the MCP server") from None
        except (ClientError, MCPError, ValidationError, ExceptionGroup) as error:
            raise _translate(error) from None

        if client.protocol_version not in _VERSIONS:
            pending = ClientError(
                "unsupported_protocol", "Server negotiated an unsupported MCP version"
            )
        else:
            try:
                yield ProtocolConnection(client, callbacks)
            except Exception as error:
                # Close the SDK's task groups before returning the caller's exception.
                pending = error
    if pending is not None:
        raise pending
