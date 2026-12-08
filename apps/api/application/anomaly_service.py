"""主动异常扫描：复用确定性诊断配方，按指标 × 维度找出显著变化。"""

from __future__ import annotations

from datetime import UTC, datetime

from contracts.anomalies import (
    AnomalyFindingRead,
    AnomalyScanRead,
    AnomalyScanRequest,
)
from contracts.diagnosis import DiagnosisContributionRead, DiagnosisRequest, DiagnosisResultRead
from contracts.errors import AppError, ErrorCode

from application.datasources import DataSourceService
from application.diagnosis_service import DiagnosisService


def _top_driver(
    result: DiagnosisResultRead,
) -> DiagnosisContributionRead | None:
    """只把与整体变化同向、绝对贡献最大的分组当作主要驱动。"""

    candidates = [
        item
        for item in result.contributions
        if item.delta != 0 and (item.delta > 0) == (result.period.delta > 0)
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda item: abs(item.delta))


def _narrative(result: DiagnosisResultRead, driver: DiagnosisContributionRead | None) -> str:
    period = result.period
    direction = "增长" if period.delta > 0 else "下降"
    text = (
        f"{period.current_label}{result.metric_label}为 {period.current_total:,.2f}，"
        f"较{period.baseline_label}的 {period.baseline_total:,.2f}"
        f"{direction} {abs(period.delta_pct or 0):.2f}%"
    )
    if driver is not None:
        role = "拉动" if driver.delta > 0 else "拖累"
        text += f"；主要{role}来自 {driver.group}（{driver.delta:+,.2f}）"
    return text + "。"


class AnomalyService:
    """主动异常扫描器；不输出因果结论，只报告可复核的显著变化。"""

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

    async def scan(
        self,
        datasource_id: str,
        payload: AnomalyScanRequest,
    ) -> AnomalyScanRead:
        capabilities = await self._diagnosis.capabilities(datasource_id)
        if (
            not capabilities.ready
            or capabilities.default_measure is None
            or capabilities.default_time_column is None
        ):
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                capabilities.message,
                status_code=422,
            )

        measure_names = [item.name for item in capabilities.measures]
        dimension_names = [item.name for item in capabilities.dimensions]
        default_dimension = capabilities.default_dimension or dimension_names[0]
        dimensions = [default_dimension] + [
            name for name in dimension_names if name != default_dimension
        ][:1]
        combos: list[tuple[str, str]] = [
            (capabilities.default_measure, dimension) for dimension in dimensions
        ]
        for name in measure_names:
            if len(combos) >= payload.max_combinations:
                break
            if name == capabilities.default_measure:
                continue
            combos.append((name, default_dimension))
        combos = combos[: payload.max_combinations]

        findings: list[AnomalyFindingRead] = []
        skipped: list[str] = []
        for metric, dimension in combos:
            try:
                result = await self._diagnosis.run(
                    datasource_id,
                    DiagnosisRequest(
                        metric=metric,
                        time_column=capabilities.default_time_column,
                        dimension=dimension,
                    ),
                )
            except AppError as error:
                skipped.append(f"{metric} × {dimension}：{error.message}")
                continue
            except Exception:
                skipped.append(f"{metric} × {dimension}：诊断执行失败")
                continue
            period = result.period
            if period.delta_pct is None or period.baseline_total == 0:
                continue
            if abs(period.delta_pct) < payload.threshold_pct:
                continue
            driver = _top_driver(result)
            findings.append(
                AnomalyFindingRead(
                    metric=result.metric_name,
                    metric_label=result.metric_label,
                    dimension=result.dimension_name,
                    dimension_label=result.dimension_label,
                    time_column=result.time_column,
                    current_label=period.current_label,
                    baseline_label=period.baseline_label,
                    current_total=period.current_total,
                    baseline_total=period.baseline_total,
                    delta=period.delta,
                    delta_pct=period.delta_pct,
                    severity=(
                        "high"
                        if abs(period.delta_pct) >= payload.threshold_pct * 2
                        else "medium"
                    ),
                    driver=driver.group if driver is not None else None,
                    driver_delta=driver.delta if driver is not None else None,
                    narrative=_narrative(result, driver),
                    verification_status=result.verification.status,
                    recipe_hash=result.recipe_hash,
                )
            )

        findings.sort(key=lambda item: (item.severity != "high", -abs(item.delta_pct)))
        return AnomalyScanRead(
            datasource_id=capabilities.datasource_id,
            datasource_name=capabilities.datasource_name,
            schema_revision=capabilities.schema_revision,
            threshold_pct=payload.threshold_pct,
            scanned_combinations=len(combos),
            skipped=skipped,
            findings=findings,
            generated_at=datetime.now(UTC),
        )
