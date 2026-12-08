"""主动异常：按确定性诊断配方扫描指标 × 维度的显著变化。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AnomalySeverity = Literal["high", "medium"]
AnomalyVerificationStatus = Literal["valid", "invalid", "insufficient"]


class AnomalyScanRequest(BaseModel):
    """一次主动扫描的阈值与组合上限；组合上限防止 HTTP 请求失控。"""

    threshold_pct: float = Field(default=10.0, ge=0.1, le=100.0)
    max_combinations: int = Field(default=4, ge=1, le=9)


class AnomalyFindingRead(BaseModel):
    """一条可复核的异常发现；所有数字来自确定性诊断结果。"""

    metric: str
    metric_label: str
    dimension: str
    dimension_label: str
    time_column: str
    current_label: str
    baseline_label: str
    current_total: float
    baseline_total: float
    delta: float
    delta_pct: float
    severity: AnomalySeverity
    driver: str | None = None
    driver_delta: float | None = None
    narrative: str
    verification_status: AnomalyVerificationStatus
    recipe_hash: str


class AnomalyScanRead(BaseModel):
    """一次扫描的完整结果；跳过的组合必须给出原因，不能静默丢弃。"""

    datasource_id: str
    datasource_name: str
    schema_revision: int = Field(ge=0)
    threshold_pct: float
    scanned_combinations: int = Field(ge=0)
    skipped: list[str] = Field(default_factory=list)
    findings: list[AnomalyFindingRead] = Field(default_factory=list)
    generated_at: datetime
