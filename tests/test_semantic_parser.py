from __future__ import annotations

from datetime import date
from pathlib import Path

from semantic.loader import SemanticCatalogRegistry
from semantic.parser import parse_question

ROOT = Path(__file__).resolve().parents[1]
CATALOG_ROOT = ROOT / "semantic_catalogs"


def _catalog():
    return SemanticCatalogRegistry.from_directory(CATALOG_ROOT).get("chatbi_sales")


def test_parses_ranked_monthly_region_question() -> None:
    result = parse_question("2026年10月各区域销售额排名", _catalog())

    assert result.matched is True
    assert result.confidence >= 0.9
    assert result.query is not None
    assert result.query.metrics == ["sales_amount"]
    assert result.query.dimensions == ["region"]
    assert result.query.time_range is not None
    assert result.query.time_range.start == "2026-10"
    assert result.query.order[0].field == "sales_amount"
    assert result.query.order[0].direction == "desc"
    assert result.query.limit == 10


def test_parses_current_month_with_injected_today() -> None:
    result = parse_question("本月销售额", _catalog(), today=date(2026, 10, 15))

    assert result.matched is True
    assert result.query is not None
    assert result.query.time_range is not None
    assert result.query.time_range.start == "2026-10"
    assert result.query.time_range.end == "2026-10"


def test_parses_mom_comparison() -> None:
    result = parse_question("2026年10月销售额环比", _catalog())

    assert result.matched is True
    assert result.query is not None
    assert result.query.comparison.type == "mom"


def test_parses_explicit_filter() -> None:
    result = parse_question("2026年10月区域为华东的销售额", _catalog())

    assert result.matched is True
    assert result.query is not None
    assert result.query.filters[0].field == "region"
    assert result.query.filters[0].value == "华东"


def test_diagnostic_question_falls_back_to_agent() -> None:
    result = parse_question("2026年10月销售额为什么下降", _catalog())

    assert result.matched is False
    assert result.query is None
    assert "诊断" in result.reason or "Agent" in result.reason


def test_unknown_metric_does_not_match() -> None:
    result = parse_question("2026年10月库存周转率是多少", _catalog())

    assert result.matched is False
    assert result.query is None
