"""Skills over MCP (SEP-2640). Transport and metadata only, no file loading."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self
from urllib.parse import quote, unquote, urlsplit

from mcp import types
from mcp.client import Client
from pydantic import AfterValidator, BaseModel, Field, ValidationError, model_validator

from .errors import ClientError

_IDENTIFIER = "io.modelcontextprotocol/skills"
_ENTRY = "/SKILL.md"


def _resource_uri(value: str) -> str:
    # Keep the original spelling, including the opaque authority of skill://.
    parts = urlsplit(value)
    if (
        not parts.scheme
        or not (parts.netloc or parts.path)
        or (parts.scheme == "skill" and not parts.netloc)
        or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value)
        or any(unquote(segment) in {".", ".."} for segment in parts.path.split("/"))
    ):
        raise ValueError("Expected an absolute resource URI")
    return value


def _directory_uri(value: str) -> str:
    _resource_uri(value)
    if value.endswith("/"):
        raise ValueError("Directory URI has a trailing slash")
    return value


def _entry_uri(value: str) -> str:
    if not value.endswith(_ENTRY) or not urlsplit(value).path.endswith(_ENTRY):
        raise ValueError("Expected a Skill entry URI")
    _directory_uri(value.removesuffix(_ENTRY))
    return value


def resolve_skill_uri(entry_uri: str, reference: str) -> str:
    """Resolve a relative file reference from a Skill root without doing I/O."""
    root = _entry_uri(entry_uri).removesuffix(_ENTRY)
    target = urlsplit(reference)
    if target.scheme or reference.startswith("/") or target.query:
        raise ValueError("Expected a relative Skill file reference")
    parts = []
    for part in target.path.split("/"):
        decoded = unquote(part)
        if decoded in ("", "."):
            continue
        if decoded == "..":
            if not parts:
                raise ValueError("Reference leaves the Skill root")
            parts.pop()
        elif "/" in decoded or "\\" in decoded:
            raise ValueError("Ambiguous Skill file reference")
        else:
            parts.append(quote(part, safe="!$&'()*+,;=:@%"))
    if not parts:
        raise ValueError("Expected a Skill file reference")
    return _resource_uri(f"{root}/{'/'.join(parts)}")


class _ListParams(BaseModel, strict=True, extra="forbid"):
    # Only validate supplied parameters. The original dict goes on the wire,
    # preserving the distinction between an absent cursor and an empty one.
    cursor: str = ""


class _DirectoryParams(_ListParams):
    uri: Annotated[str, AfterValidator(_directory_uri)]


class _LookupParams(BaseModel, strict=True, extra="forbid"):
    uri: Annotated[str, AfterValidator(_entry_uri)]


class _File(BaseModel, strict=True, extra="allow"):
    uri: Annotated[str, AfterValidator(_resource_uri)]
    size: int = Field(ge=0)
    digest: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class _Skill(types.Result, strict=True, extra="allow"):
    uri: Annotated[str, AfterValidator(_entry_uri)]
    frontmatter: dict[str, Any]
    resources: list[_File] | Literal["dynamic"]

    @model_validator(mode="after")
    def check_entry(self) -> Self:
        root = self.uri.removesuffix(_ENTRY)
        parts = urlsplit(root)
        name = unquote((parts.path or parts.netloc).rsplit("/", 1)[-1])
        description = self.frontmatter.get("description")
        if (
            self.frontmatter.get("name") != name
            or not isinstance(description, str)
            or not description.strip()
        ):
            raise ValueError("Invalid Skill frontmatter")
        if self.resources != "dynamic":
            uris = {file.uri for file in self.resources}
            if len(uris) != len(self.resources) or self.uri not in uris:
                raise ValueError("Expected unique files including SKILL.md")
            if any(not uri.startswith(root + "/") or uri.endswith("/") for uri in uris):
                raise ValueError("File outside Skill root")
        return self


class _Complete(types.Result, strict=True, extra="allow"):
    result_type: Literal["complete"]
    ttl_ms: int = Field(ge=0)
    cache_scope: Literal["public", "private"]


class _Page(_Complete):
    next_cursor: str | None = None


class _Listing(_Page):
    skills: list[_Skill]


class _Lookup(_Complete):
    skill: _Skill


class _Child(types.Resource, strict=True, extra="allow"):
    uri: Annotated[str, AfterValidator(_resource_uri)]
    size: int | None = Field(default=None, ge=0)


class _Directory(_Page):
    resources: list[_Child]


METHODS: dict[str, tuple[type[BaseModel], type[_Complete]]] = {
    "skills/list": (_ListParams, _Listing),
    "skills/get": (_LookupParams, _Lookup),
    "resources/directory/read": (_DirectoryParams, _Directory),
}


async def request(client: Client, method: str, params: dict[str, Any]) -> types.Result:
    capabilities = client.server_capabilities
    settings = (capabilities.extensions or {}).get(_IDENTIFIER)
    if (
        capabilities.resources is None
        or settings is None
        or (
            method == "resources/directory/read"
            and settings.get("directoryRead") is not True
        )
    ):
        raise ClientError(
            "unsupported_capability",
            "Server did not declare the required Skills capability",
        )

    params_model, result_model = METHODS[method]
    try:
        params_model.model_validate(params)
    except ValidationError:
        raise ClientError(
            "invalid_params", "Invalid Skills request parameters"
        ) from None

    message = types.Request[dict[str, Any], str](method=method, params=params)
    result = await client.session.send_request(message, result_model)
    if isinstance(result, _Lookup):
        if result.skill.uri != params["uri"] or "nextCursor" in (
            result.model_extra or {}
        ):
            raise ClientError("protocol_error", "Invalid response to skills/get")
    if isinstance(result, _Directory) and any(
        child.uri.rpartition("/")[0] != params["uri"] or child.uri.endswith("/")
        for child in result.resources
    ):
        raise ClientError("protocol_error", "Expected direct directory children")
    return result
