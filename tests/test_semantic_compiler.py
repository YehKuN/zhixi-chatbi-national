from __future__ import annotations

from pathlib import Path

import pytest
from contracts.datasources import SchemaColumnRead, SchemaSummaryRead, SchemaTableRead
from contracts.semantic import (
    MetricDefinition,
    MQLFilter,
    MQLQuery,
    MQLTimeRange,
)
from semantic.compiler import compile_semantic_query
from semantic.errors import SemanticCompileError, SemanticValidationError
from semantic.loader import SemanticCatalogRegistry

ROOT = Path(__file__).resolve().parents[1]
CATALOG_ROOT = ROOT / "semantic_catalogs"
COLUMNS = [
    "order_id",
    "order_date",
    "region",
    "city",
    "customer_id",
    "customer_name",
    "product",
    "customer_segment",
    "channel",
    "order_time",
    "order_amount",
    "cost_amount",
    "gross_profit",
    "payment_status",
    "sales_rep",
]


@pytest.fixture
def catalog():
    registry = SemanticCatalogRegistry.from_directory(CATALOG_ROOT)
    return registry.match(_schema())


def _schema() -> SchemaSummaryRead:
    return SchemaSummaryRead(
        datasource_id="ds_semantic",
        dialect="duckdb",
        tables=[
            SchemaTableRead(
                name="dataset",
                columns=[
                    SchemaColumnRead(name=item, type="TEXT", nullable=True)
                    for item in COLUMNS
                ],
            )
        ],
    )


def test_compiles_additive_metric_with_dimension_and_time(catalog) -> None:
    compiled = compile_semantic_query(
        catalog,
        MQLQuery(
            metrics=["sales_amount"],
            dimensions=["region"],
            time_range=MQLTimeRange(start="2026-10", end="2026-10"),
            limit=10,
        ),
        dialect="duckdb",
        schema=_schema(),
    )

    assert 'SUM(t.order_amount) AS "sales_amount"' in compiled.sql
    assert 't.region AS "region"' in compiled.sql
    assert "GROUP BY t.region" in compiled.sql
    assert "LIMIT 10" in compiled.sql
    assert compiled.explanation.metrics[0].name == "销售额"


def test_compiles_ratio_metric_and_percent_explanation(catalog) -> None:
    compiled = compile_semantic_query(
        catalog,
        MQLQuery(metrics=["gross_margin"], dimensions=["channel"]),
        dialect="duckdb",
        schema=_schema(),
    )

    assert "NULLIF(SUM(t.order_amount), 0)" in compiled.sql
    assert compiled.explanation.metrics[0].format == "percent"


def test_compiles_mom_comparison_with_previous_month(catalog) -> None:
    compiled = compile_semantic_query(
        catalog,
        MQLQuery(
            metrics=["sales_amount"],
            time_range=MQLTimeRange(start="2026-10", end="2026-10"),
            comparison={"type": "mom"},
        ),
        dialect="duckdb",
        schema=_schema(),
    )

    assert '"__period"' in compiled.sql
    assert "2026-09" in compiled.sql
    assert "CASE WHEN" in compiled.sql


def test_compiles_filter_with_in_and_escapes_values(catalog) -> None:
    compiled = compile_semantic_query(
        catalog,
        MQLQuery(
            metrics=["sales_amount"],
            dimensions=["channel"],
            filters=[MQLFilter(field="region", op="in", value=["华东", "华南"])],
        ),
        dialect="duckdb",
        schema=_schema(),
    )

    assert "t.region IN ('华东', '华南')" in compiled.sql


def test_rejects_unknown_metric(catalog) -> None:
    with pytest.raises(SemanticValidationError) as exc:
        compile_semantic_query(
            catalog,
            MQLQuery(metrics=["not_exists"]),
            dialect="duckdb",
            schema=_schema(),
        )

    assert exc.value.code == "SEMANTIC_METRIC_UNKNOWN"


def test_rejects_dimension_not_allowed_by_metric(catalog) -> None:
    limited = MetricDefinition(
        id="limited_metric",
        name="受限指标",
        formula="COUNT(*)",
        format="integer",
        dimensions=["region"],
    )
    limited_catalog = catalog.model_copy(update={"metrics": [*catalog.metrics, limited]})

    with pytest.raises(SemanticValidationError) as exc:
        compile_semantic_query(
            limited_catalog,
            MQLQuery(metrics=["limited_metric"], dimensions=["city"]),
            dialect="duckdb",
            schema=_schema(),
        )

    assert exc.value.code == "SEMANTIC_DIMENSION_NOT_ALLOWED"


def test_rejects_formula_with_select(catalog) -> None:
    bad_metric = MetricDefinition(
        id="bad_metric",
        name="坏指标",
        formula="(SELECT 1)",
        format="number",
        dimensions=["region"],
    )
    bad_catalog = catalog.model_copy(update={"metrics": [*catalog.metrics, bad_metric]})

    with pytest.raises(SemanticCompileError) as exc:
        compile_semantic_query(
            bad_catalog,
            MQLQuery(metrics=["bad_metric"]),
            dialect="duckdb",
            schema=_schema(),
        )

    assert exc.value.code in {
        "SEMANTIC_EXPRESSION_FORBIDDEN",
        "SEMANTIC_EXPRESSION_INVALID",
    }


def test_rejects_unknown_formula_column(catalog) -> None:
    bad_metric = MetricDefinition(
        id="bad_metric",
        name="坏指标",
        formula="SUM(not_exists)",
        format="number",
    )
    bad_catalog = catalog.model_copy(update={"metrics": [*catalog.metrics, bad_metric]})

    with pytest.raises(SemanticCompileError) as exc:
        compile_semantic_query(
            bad_catalog,
            MQLQuery(metrics=["bad_metric"]),
            dialect="duckdb",
            schema=_schema(),
        )

    assert exc.value.code == "SEMANTIC_COLUMN_UNKNOWN"
