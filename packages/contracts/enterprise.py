from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ApiKeyScope = Literal["read", "write"]


class EnterpriseUsageRead(BaseModel):
    """当前企业自然月用量与配额；空配额表示不限制。"""

    enterprise_code: str
    period_start: datetime
    period_end: datetime
    runs_used: int
    tokens_used: int
    member_count: int
    monthly_run_quota: int | None
    monthly_token_quota: int | None
    remaining_runs: int | None
    remaining_tokens: int | None


class ApiKeyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    scopes: list[ApiKeyScope] = Field(default_factory=lambda: ["read", "write"])
    expires_at: datetime | None = None


class ApiKeyRead(BaseModel):
    id: str
    name: str
    prefix: str
    scopes: list[ApiKeyScope]
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None


class ApiKeyCreatedRead(ApiKeyRead):
    """创建时仅返回一次明文 key；之后只能看到 prefix。"""

    key: str


class ApiKeyListRead(BaseModel):
    items: list[ApiKeyRead]
    total: int
