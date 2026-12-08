"""What-if 情景模拟：在当前期分组值上做确定性线性调整。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class WhatIfAdjustment(BaseModel):
    """对单个维度分组的百分比调整；-100% 表示该分组归零。"""

    group: str = Field(min_length=1, max_length=200)
    change_pct: float = Field(ge=-100.0, le=500.0)


class WhatIfRequest(BaseModel):
    """一次情景模拟的受约束输入；复用经营诊断的指标/维度/时间三元组。"""

    metric: str = Field(min_length=1, max_length=128)
    dimension: str = Field(min_length=1, max_length=128)
    time_column: str = Field(min_length=1, max_length=128)
    adjustments: list[WhatIfAdjustment] = Field(min_length=1, max_length=12)
    top_n: int = Field(default=12, ge=3, le=12)


class WhatIfGroupRead(BaseModel):
    """一个分组在情景前后的确定性数值。"""

    group: str
    current_value: float
    change_pct: float
    adjusted_value: float
    delta: float


class WhatIfRead(BaseModel):
    """情景模拟结果；只做线性外推，不构成预测或因果结论。"""

    datasource_id: str
    datasource_name: str
    metric: str
    metric_label: str
    dimension: str
    dimension_label: str
    current_label: str
    original_total: float
    adjusted_total: float
    delta: float
    delta_pct: float | None
    groups: list[WhatIfGroupRead] = Field(default_factory=list)
    verification_status: Literal["valid", "invalid", "insufficient"]
    recipe_hash: str
    note: str
    generated_at: datetime
