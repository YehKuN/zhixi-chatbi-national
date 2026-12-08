from __future__ import annotations

from pathlib import Path

from contracts.semantic import SemanticParseResult
from semantic.context import build_context_pack
from semantic.loader import SemanticCatalogRegistry
from semantic.parser import parse_question

ROOT = Path(__file__).resolve().parents[1]
CATALOGS = ROOT / "semantic_catalogs"


def _catalog():
    return SemanticCatalogRegistry.from_directory(CATALOGS).get("chatbi_sales")


def test_builds_ready_context_pack_with_metric_dimension_and_schema() -> None:
    catalog = _catalog()
    parsed = parse_question("2026年10月各区域销售额排名", catalog)
    pack = build_context_pack("2026年10月各区域销售额排名", catalog, parsed=parsed)

    assert pack.coverage.ready is True
    assert set(pack.coverage.resolved_slots) >= {"metric", "time_range", "dimension"}
    assert any(item.kind == "metric" and item.id == "metric:sales_amount" for item in pack.items)
    assert any(item.kind == "dimension" and item.id == "dimension:region" for item in pack.items)
    assert any(item.kind == "schema" for item in pack.items)
    assert pack.budget.used_tokens <= pack.budget.max_tokens
    assert any(trace.startswith("coverage:ready") for trace in pack.trace)


def test_context_pack_trims_to_budget() -> None:
    catalog = _catalog()
    parsed = parse_question("2026年10月各区域销售额排名", catalog)
    pack = build_context_pack(
        "2026年10月各区域销售额排名",
        catalog,
        parsed=parsed,
        max_tokens=128,
    )

    assert pack.budget.used_tokens <= pack.budget.max_tokens
    assert pack.budget.trimmed is True
    assert pack.budget.dropped_items >= 1
    assert any("裁剪" in warning for warning in pack.warnings)


def test_unmatched_question_is_not_ready() -> None:
    catalog = _catalog()
    parsed = parse_question("2026年10月各区域表现怎么样", catalog)
    pack = build_context_pack("2026年10月各区域表现怎么样", catalog, parsed=parsed)

    assert parsed.matched is False
    assert pack.coverage.ready is False
    assert pack.warnings


def test_dimension_hint_without_dimension_is_not_ready() -> None:
    catalog = _catalog()
    parsed = SemanticParseResult(
        question="各区域销售额",
        matched=True,
        confidence=0.9,
        query={
            "metrics": ["sales_amount"],
            "dimensions": [],
            "filters": [],
            "time_range": None,
            "comparison": {"type": "none"},
            "order": [],
            "limit": 100,
        },
    )
    pack = build_context_pack("各区域销售额", catalog, parsed=parsed)

    assert pack.coverage.ready is False
    assert "dimension" in pack.coverage.missing_slots
