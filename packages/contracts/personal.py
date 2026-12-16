"""个人关注与预警监控的共享契约。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

FavoriteTarget = Literal["alert", "report", "session"]
MonitorState = Literal["active", "paused"]
MonitorStatus = Literal["ok", "changed", "resolved", "failed"]


class FavoriteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    target_type: FavoriteTarget
    target_key: str = Field(min_length=1, max_length=400)
    title: str = Field(min_length=1, max_length=300)
    subtitle: str | None = Field(default=None, max_length=300)
    meta: dict[str, Any] | None = None


class FavoriteRead(BaseModel):
    id: str
    target_type: FavoriteTarget
    target_key: str
    title: str
    subtitle: str | None
    meta: dict[str, Any] | None
    created_at: datetime


class FavoriteListRead(BaseModel):
    items: list[FavoriteRead]
    total: int


class MonitorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    datasource_id: str = Field(min_length=1, max_length=120)
    alert_code: str = Field(min_length=1, max_length=40)
    alert_subject: str = Field(default="", max_length=200)
    title: str = Field(min_length=1, max_length=300)
    threshold_pct: float = Field(default=10, ge=0, le=100)
    schedule_spec: str = Field(default="daily:09:00", min_length=1, max_length=64)


class MonitorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    state: MonitorState | None = None
    threshold_pct: float | None = Field(default=None, ge=0, le=100)
    schedule_spec: str | None = Field(default=None, min_length=1, max_length=64)


class MonitorRead(BaseModel):
    id: str
    datasource_id: str
    datasource_name: str | None
    alert_code: str
    alert_subject: str | None
    title: str
    threshold_pct: float
    schedule_spec: str
    state: MonitorState
    last_status: MonitorStatus | None
    last_value: float | None
    last_detail: str | None
    last_checked_at: datetime | None
    created_at: datetime


class MonitorListRead(BaseModel):
    items: list[MonitorRead]
    total: int


class MonitorRunRead(BaseModel):
    id: str
    monitor_id: str
    status: MonitorStatus
    summary: str | None
    value: float | None
    created_at: datetime


class MonitorRunListRead(BaseModel):
    items: list[MonitorRunRead]
    total: int


class FavoriteCounts(BaseModel):
    alert: int = 0
    report: int = 0
    session: int = 0


class MeSummaryRead(BaseModel):
    favorites: FavoriteCounts
    monitors_active: int
    monitors_changed: int
    last_change_at: datetime | None
