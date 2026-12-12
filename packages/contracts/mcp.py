"""通用 MCP 服务登记与调用的共享契约。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field


class McpServerCreate(BaseModel):
    """登记 MCP 服务；凭据只给环境变量名，密码值不进数据库。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=80)
    endpoint: AnyHttpUrl
    allowed_tools: list[str] = Field(default_factory=list, max_length=100)
    timeout_seconds: int = Field(default=15, ge=1, le=60)
    auth_env_key: str | None = Field(
        default=None,
        max_length=120,
        pattern=r"^[A-Z][A-Z0-9_]{2,119}$",
    )
    enabled: bool = True


class McpServerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    allowed_tools: list[str] | None = Field(default=None, max_length=100)
    timeout_seconds: int | None = Field(default=None, ge=1, le=60)
    auth_env_key: str | None = Field(
        default=None,
        max_length=120,
        pattern=r"^[A-Z][A-Z0-9_]{2,119}$",
    )
    enabled: bool | None = None


class McpServerRead(BaseModel):
    id: str
    name: str
    endpoint: str
    allowed_tools: list[str]
    timeout_seconds: int
    auth_env_key: str | None
    has_credential: bool
    enabled: bool
    created_at: datetime
    updated_at: datetime


class McpServerListRead(BaseModel):
    items: list[McpServerRead]
    total: int


class McpToolRead(BaseModel):
    name: str
    description: str | None = None
    input_schema: dict[str, Any] = Field(default_factory=dict)


class McpToolListRead(BaseModel):
    server_id: str
    items: list[McpToolRead]
    total: int


class McpToolCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    arguments: dict[str, Any] = Field(default_factory=dict)


class McpToolCallRead(BaseModel):
    server_id: str
    tool: str
    content: str
    is_error: bool = False
    elapsed_ms: int = Field(ge=0)
