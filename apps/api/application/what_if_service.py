"""What-if 服务：复用经营诊断的当前期分组值，计算线性情景。"""

from __future__ import annotations

from datetime import UTC, datetime

from contracts.diagnosis import DiagnosisRequest
from contracts.errors import AppError, ErrorCode
from contracts.what_if import WhatIfGroupRead, WhatIfRead, WhatIfRequest

from application.datasources import DataSourceService
from application.diagnosis_service import DiagnosisService

NOTE = "情景为确定性线性调整，只用于比较不同假设下的规模变化，不构成预测或因果结论。"


class WhatIfService:
    """按分组百分比调整当前期数值；所有输入必须对应当前数据源真实字段。"""

    def __init__(
        self,
        datasources: DataSourceService,
        *,
        query_timeout_seconds: int = 30,
    ) -> None:
        self._diagnosis = DiagnosisService(
            datasources,
            query_timeout_seconds=query_timeout_seconds,
        )

    async def simulate(self, datasource_id: str, payload: WhatIfRequest) -> WhatIfRead:
        groups_seen: set[str] = set()
        for adjustment in payload.adjustments:
            if adjustment.group in groups_seen:
                raise AppError(
                    ErrorCode.VALIDATION_ERROR,
                    f"分组「{adjustment.group}」重复调整，请合并为一条",
                    status_code=422,
                )
            groups_seen.add(adjustment.group)

        result = await self._diagnosis.run(
            datasource_id,
            DiagnosisRequest(
                metric=payload.metric,
                time_column=payload.time_column,
                dimension=payload.dimension,
                top_n=payload.top_n,
            ),
        )
        contributions = list(result.contributions)
        if result.others is not None:
            contributions.append(result.others)
        known_groups = {item.group for item in contributions}
        unknown = sorted(groups_seen - known_groups)
        if unknown:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "调整的分组不在当前期数据中",
                status_code=422,
                details={"unknown_groups": unknown, "available_groups": sorted(known_groups)[:20]},
            )

        rates = {item.group: item.change_pct for item in payload.adjustments}
        groups: list[WhatIfGroupRead] = []
        adjustment_total = 0.0
        for contribution in contributions:
            rate = rates.get(contribution.group, 0.0)
            delta = contribution.current_value * rate / 100.0
            adjustment_total += delta
            groups.append(
                WhatIfGroupRead(
                    group=contribution.group,
                    current_value=round(contribution.current_value, 4),
                    change_pct=rate,
                    adjusted_value=round(contribution.current_value + delta, 4),
                    delta=round(delta, 4),
                )
            )

        original_total = result.period.current_total
        adjusted_total = original_total + adjustment_total
        delta_pct = None
        if original_total != 0:
            delta_pct = round(adjustment_total / original_total * 100.0, 4)
        return WhatIfRead(
            datasource_id=result.datasource_id,
            datasource_name=result.datasource_name,
            metric=result.metric_name,
            metric_label=result.metric_label,
            dimension=result.dimension_name,
            dimension_label=result.dimension_label,
            current_label=result.period.current_label,
            original_total=round(original_total, 4),
            adjusted_total=round(adjusted_total, 4),
            delta=round(adjustment_total, 4),
            delta_pct=delta_pct,
            groups=groups,
            verification_status=result.verification.status,
            recipe_hash=result.recipe_hash,
            note=NOTE,
            generated_at=datetime.now(UTC),
        )
