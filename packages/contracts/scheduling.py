"""定时告警扫描与自动周报的共享契约。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ScheduleKind = Literal["anomaly_scan", "weekly_report"]
ScheduleStatus = Literal["running", "succeeded", "failed"]


class ScheduledJobCreate(BaseModel):
    """schedule_spec 支持 every:<分钟> / daily:<HH:MM> / weekly:<1-7>:<HH:MM>。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    kind: ScheduleKind
    datasource_id: str | None = Field(default=None, max_length=120)
    schedule_spec: str = Field(min_length=1, max_length=64)
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class ScheduledJobUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    schedule_spec: str | None = Field(default=None, min_length=1, max_length=64)
    datasource_id: str | None = Field(default=None, max_length=120)
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class ScheduledJobRead(BaseModel):
    id: str
    kind: ScheduleKind
    datasource_id: str | None
    schedule_spec: str
    config: dict[str, Any]
    enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime


class ScheduledJobListRead(BaseModel):
    items: list[ScheduledJobRead]
    total: int


class ScheduleRunRead(BaseModel):
    id: str
    job_id: str
    status: ScheduleStatus
    started_at: datetime
    finished_at: datetime | None
    summary: dict[str, Any] | None
    markdown: str | None
    error_code: str | None
    error_message: str | None


class ScheduleRunListRead(BaseModel):
    items: list[ScheduleRunRead]
    total: int
