"""企业 Webhook 的共享契约；URL 只回脱敏地址。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

WebhookStatus = str | None


class WebhookCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2000)
    enabled: bool = True


class WebhookUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, min_length=1, max_length=2000)
    enabled: bool | None = None


class WebhookRead(BaseModel):
    id: str
    name: str
    url_masked: str
    enabled: bool
    last_status: WebhookStatus
    last_error: str | None
    last_sent_at: datetime | None
    created_at: datetime


class WebhookListRead(BaseModel):
    items: list[WebhookRead]
    total: int


class WebhookTestRead(BaseModel):
    ok: bool
    status_code: int | None
    elapsed_ms: int
    error: str | None
