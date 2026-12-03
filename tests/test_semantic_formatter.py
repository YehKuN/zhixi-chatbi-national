from __future__ import annotations

from contracts.semantic import (
    DimensionExplanation,
    MetricExplanation,
    MQLTimeRange,
    SemanticExplanation,
    SemanticQueryRead,
)
from semantic.formatter import format_semantic_answer


def _result(
    rows: list[list[object]],
    columns: list[str],
    *,
    row_count: int | None = None,
    dimensions: list[DimensionExplanation] | None = None,
) -> SemanticQueryRead:
    return SemanticQueryRead(
        catalog_id="chatbi_sales",
        catalog_version=1,
        dialect="duckdb",
        sql="SELECT 1",
        columns=columns,
        rows=rows,
        row_count=row_count if row_count is not None else len(rows),
        audit_log_id="audit_1",
        artifact_id="artifact_1",
        elapsed_ms=12,
        explanation=SemanticExplanation(
            metrics=[
                MetricExplanation(
                    id="sales_amount",
                    name="销售额",
                    definition="订单金额合计",
                    formula="SUM(order_amount)",
                    format="currency",
                    unit="元",
                )
            ],
            dimensions=(
                [
                    DimensionExplanation(
                        id="region", name="区域", type="categorical", format="text"
                    )
                ]
                if dimensions is None
                else dimensions
            ),
            time_dimension="month",
            time_range=MQLTimeRange(start="2026-10", end="2026-10"),
        ),
    )


def test_formats_single_value_as_sentence() -> None:
    answer = format_semantic_answer(
        _result([[853824.14]], ["sales_amount"], dimensions=[])
    )

    assert "销售额为 **853,824.14 元**" in answer
    assert "SQL 审计号" in answer
    assert "audit_1" in answer


def test_formats_multi_row_table_and_truncates() -> None:
    rows = [[float(index), f"区域{index}"] for index in range(30)]
    answer = format_semantic_answer(
        _result(rows, ["sales_amount", "region"], row_count=30)
    )

    assert "| 销售额 | 区域 |" in answer
    assert "仅展示前 20 行" in answer
    assert "区域29" not in answer
