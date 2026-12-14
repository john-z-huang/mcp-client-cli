"""Schema, validation and atomic storage for mcp-servers.json."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

ProtocolMode = Literal["auto", "legacy"]
_EnvironmentNames = list[Annotated[str, Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]]
_ENVIRONMENT_NAMES = TypeAdapter(_EnvironmentNames)


class ConfigError(Exception):
    """A configuration error that omits sensitive input values."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


def validate_pass_env(names: list[str] | None) -> list[str]:
    if names is None:
        return []
    try:
        return _ENVIRONMENT_NAMES.validate_python(names)
    except ValidationError:
        raise ConfigError(
            "invalid_arguments", "Expected environment variable names without values"
        ) from None


class ServerConfig(BaseModel):
    """Configuration for an explicitly trusted local executable."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    transport: Literal["stdio"] = "stdio"
    command: str
    args: list[str] = Field(default_factory=list)
    no_default_pass_env: bool = Field(default=False, strict=True)
    pass_env: _EnvironmentNames = Field(default_factory=list)
    cwd: Path | None = None
    mode: ProtocolMode = "auto"
    startup_timeout: float = Field(default=15, gt=0)
    request_timeout: float = Field(default=120, gt=0)
    idle_timeout: float = Field(default=60, gt=0)
    max_session_age: float = Field(default=3600, gt=0)
    input_timeout: float = Field(default=60, gt=0)
    elicitation: bool = False
    roots: list[Path] = Field(default_factory=list)
    sampling: bool = False
    tasks: bool = False

    @classmethod
    def from_input(cls, value: Any) -> Self:
        """Validate an individual server without exposing its input values."""
        try:
            return cls.model_validate(value)
        except ValidationError as error:
            fields = sorted(
                {
                    str(item["loc"][0])
                    for item in error.errors(include_input=False)
                    if item["loc"] and item["loc"][0] in cls.model_fields
                }
            )
            detail = f" ({', '.join(fields)})" if fields else ""
            raise ConfigError(
                "invalid_config", f"Invalid server configuration{detail}"
            ) from None

    @model_validator(mode="before")
    @classmethod
    def discard_legacy_settings(cls, value: Any) -> Any:
        if isinstance(value, dict):
            obsolete = {"allowed_tools", "env", "env_vars"}
            return {key: item for key, item in value.items() if key not in obsolete}
        return value

    @field_validator("command")
    @classmethod
    def absolute_command(cls, value: str) -> str:
        if not Path(value).is_absolute() or "\0" in value:
            raise ValueError("command must be an absolute executable path")
        return value

    @field_validator("cwd", "roots")
    @classmethod
    def absolute_paths(
        cls, value: Path | list[Path] | None
    ) -> Path | list[Path] | None:
        paths = value if isinstance(value, list) else [] if value is None else [value]
        if any(not path.is_absolute() or "\0" in str(path) for path in paths):
            raise ValueError("paths must be absolute")
        return value

    @field_validator("args")
    @classmethod
    def valid_arguments(cls, args: list[str]) -> list[str]:
        if any("\0" in arg for arg in args):
            raise ValueError("arguments cannot contain NUL")
        return args


class RegisteredServer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identity: str
    config: ServerConfig


class RegistryData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Literal[1] = 1
    default_pass_env: _EnvironmentNames = Field(default_factory=list)
    servers: dict[str, RegisteredServer] = Field(default_factory=dict)

    def for_launch(self, config: ServerConfig) -> ServerConfig:
        """Apply global defaults without changing the saved server configuration."""
        if config.no_default_pass_env or not self.default_pass_env:
            return config
        return config.model_copy(
            update={"pass_env": self.default_pass_env + config.pass_env}
        )


def default_registry_path() -> Path:
    root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return root / "mcp-client-cli" / "mcp-servers.json"


def resolve_registry_path(path: str | Path | None = None) -> Path:
    return Path(path or default_registry_path()).expanduser().resolve()


def read_registry(path: str | Path | None = None) -> RegistryData:
    """Read a fresh snapshot. Only a missing file represents an empty registry."""
    return _read(resolve_registry_path(path))


def _read(path: Path) -> RegistryData:
    try:
        return RegistryData.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return RegistryData()
    except (OSError, ValidationError):
        raise ConfigError("registry_error", "Cannot read the server registry") from None


@contextmanager
def edit_registry(
    path: str | Path | None = None,
) -> Generator[RegistryData, None, None]:
    """Hold the lock across the read and write. Only commit successful edits."""
    path = resolve_registry_path(path)
    lock_path = path.with_name(path.name + ".lock")
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "rb+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = _read(path)
            yield data
            _replace(path, data)
    except OSError:
        raise ConfigError(
            "registry_error", "Cannot update the server registry"
        ) from None


def _replace(path: Path, data: RegistryData) -> None:
    # In-place changes to lists and mappings bypass Pydantic's field validation.
    try:
        data = RegistryData.model_validate(data.model_dump(warnings=False))
    except ValidationError:
        raise ConfigError("registry_error", "Invalid server registry") from None

    # Keep the file format version and server map even for an empty registry.
    fields = data.model_dump(mode="json", exclude_defaults=True)
    fields.setdefault("servers", {})
    payload = json.dumps(
        {"version": data.version, **fields}, indent=2, ensure_ascii=False
    )
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write((payload + "\n").encode())
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
