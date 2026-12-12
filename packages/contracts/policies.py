"""企业数据访问策略与指标授权的共享契约。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AccessRole = Literal["enterprise_admin", "analyst", "viewer"]


class AccessPolicyCreate(BaseModel):
    """按角色定义行级过滤与列级遮蔽；表名留空表示该数据源所有表。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    role: AccessRole
    datasource_id: str | None = Field(default=None, max_length=120)
    table_name: str | None = Field(default=None, max_length=200)
    row_filter: str | None = Field(default=None, max_length=500)
    mask_columns: list[str] = Field(default_factory=list, max_length=200)
    enabled: bool = True


class AccessPolicyUpdate(BaseModel):
    """局部更新；未传字段保持原值，row_filter 传空字符串表示清除过滤。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    table_name: str | None = Field(default=None, max_length=200)
    row_filter: str | None = Field(default=None, max_length=500)
    mask_columns: list[str] | None = Field(default=None, max_length=200)
    enabled: bool | None = None


class AccessPolicyRead(BaseModel):
    id: str
    datasource_id: str | None
    role: AccessRole
    table_name: str | None
    row_filter: str | None
    mask_columns: list[str]
    enabled: bool
    created_at: datetime
    updated_at: datetime


class AccessPolicyListRead(BaseModel):
    items: list[AccessPolicyRead]
    total: int


class MetricGrantUpdate(BaseModel):
    """替换某一角色在数据源上的指标白名单；allowed_metrics 为空表示不限制。"""

    model_config = ConfigDict(extra="forbid")

    datasource_id: str | None = Field(default=None, max_length=120)
    role: AccessRole
    allowed_metrics: list[str] = Field(default_factory=list, max_length=200)


class MetricGrantRead(BaseModel):
    role: AccessRole
    datasource_id: str | None
    allowed_metrics: list[str]


class MetricGrantListRead(BaseModel):
    items: list[MetricGrantRead]
    total: int
