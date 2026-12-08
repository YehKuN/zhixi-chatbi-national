"""Shadow 观测 / 语义路由评测：不调用模型，只评估解析、编译与回退决策。"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps" / "api"))
sys.path.insert(0, str(ROOT / "packages"))

from contracts.datasources import SchemaColumnRead, SchemaSummaryRead, SchemaTableRead  # noqa: E402
from contracts.semantic import SemanticCatalog  # noqa: E402
from semantic.compiler import compile_semantic_query  # noqa: E402
from semantic.errors import SemanticError  # noqa: E402
from semantic.expressions import parse_expression  # noqa: E402
from semantic.loader import SemanticCatalogRegistry  # noqa: E402
from semantic.parser import parse_question  # noqa: E402
from sqlglot import exp  # noqa: E402

TODAY = date(2026, 12, 8)


@dataclass
class CaseResult:
    case_id: str
    catalog: str
    question: str
    expected: str
    predicted: str
    matched: bool
    compiled: bool
    confidence: float
    predicted_metrics: list[str] = field(default_factory=list)
    predicted_dimensions: list[str] = field(default_factory=list)
    predicted_comparison: str = "none"
    predicted_filter: str | None = None
    predicted_limit: int | None = None
    slot_ok: bool = False
    reason: str = ""


def _schema_for(catalog: SemanticCatalog) -> SchemaSummaryRead:
    columns: set[str] = set(catalog.match_columns)
    for metric in catalog.metrics:
        expression = parse_expression(metric.formula, dialect="duckdb")
        columns.update(item.name for item in expression.find_all(exp.Column))
    for dimension in catalog.dimensions:
        if dimension.column:
            columns.add(dimension.column)
        elif dimension.expression:
            expression = parse_expression(dimension.expression, dialect="duckdb")
            columns.update(item.name for item in expression.find_all(exp.Column))
    return SchemaSummaryRead(
        datasource_id=f"eval_{catalog.id}",
        dialect="duckdb",
        tables=[
            SchemaTableRead(
                name=catalog.model.table,
                columns=[
                    SchemaColumnRead(name=name, type="TEXT", nullable=True)
                    for name in sorted(columns)
                ],
            )
        ],
    )


def _slot_ok(case: dict, result: CaseResult) -> bool:
    expected_metrics = set(case.get("metrics") or [])
    expected_dimensions = set(case.get("dimensions") or [])
    if not expected_metrics.issubset(set(result.predicted_metrics)):
        return False
    if not expected_dimensions.issubset(set(result.predicted_dimensions)):
        return False
    if case.get("comparison") and case["comparison"] != result.predicted_comparison:
        return False
    if case.get("filter") and case["filter"] != result.predicted_filter:
        return False
    expected_limit = case.get("limit")
    if expected_limit is not None and result.predicted_limit != expected_limit:
        return False
    return True


def _is(item: CaseResult, expected: str, predicted: str) -> bool:
    return item.expected == expected and item.predicted == predicted


def evaluate(golden: Path, catalog_root: Path) -> dict:
    registry = SemanticCatalogRegistry.from_directory(catalog_root)
    results: list[CaseResult] = []
    for line in golden.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        catalog = registry.get(case["catalog"])
        parsed = parse_question(case["question"], catalog, today=TODAY)
        predicted = "fallback"
        compiled = False
        predicted_metrics: list[str] = []
        predicted_dimensions: list[str] = []
        comparison = "none"
        filter_field = None
        limit = None
        if parsed.matched and parsed.query is not None:
            predicted = "route"
            predicted_metrics = list(parsed.query.metrics)
            predicted_dimensions = list(parsed.query.dimensions)
            comparison = parsed.query.comparison.type
            filter_field = parsed.query.filters[0].field if parsed.query.filters else None
            limit = parsed.query.limit
            try:
                compile_semantic_query(
                    catalog,
                    parsed.query,
                    dialect="duckdb",
                    schema=_schema_for(catalog),
                )
                compiled = True
            except SemanticError:
                predicted = "fallback"
        result = CaseResult(
            case_id=case["id"],
            catalog=case["catalog"],
            question=case["question"],
            expected=case["expect"],
            predicted=predicted,
            matched=parsed.matched,
            compiled=compiled,
            confidence=parsed.confidence,
            predicted_metrics=predicted_metrics,
            predicted_dimensions=predicted_dimensions,
            predicted_comparison=comparison,
            predicted_filter=filter_field,
            predicted_limit=limit,
            reason=parsed.reason,
        )
        result.slot_ok = predicted == "route" and _slot_ok(case, result)
        results.append(result)

    true_positive = [item for item in results if _is(item, "route", "route")]
    false_positive = [item for item in results if _is(item, "fallback", "route")]
    false_negative = [item for item in results if _is(item, "route", "fallback")]
    true_negative = [item for item in results if _is(item, "fallback", "fallback")]
    routed = true_positive + false_positive
    compile_ok = [item for item in routed if item.compiled]
    slot_ok = [item for item in true_positive if item.slot_ok]

    def ratio(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 4) if denominator else 0.0

    summary = {
        "total": len(results),
        "expected_route": len(true_positive) + len(false_negative),
        "expected_fallback": len(true_negative) + len(false_positive),
        "routed": len(routed),
        "true_positive": len(true_positive),
        "false_positive": len(false_positive),
        "false_negative": len(false_negative),
        "true_negative": len(true_negative),
        "route_precision": ratio(len(true_positive), len(routed)),
        "route_recall": ratio(len(true_positive), len(true_positive) + len(false_negative)),
        "fallback_accuracy": ratio(len(true_negative), len(true_negative) + len(false_positive)),
        "accuracy": ratio(len(true_positive) + len(true_negative), len(results)),
        "compile_success_rate": ratio(len(compile_ok), len(routed)),
        "slot_accuracy": ratio(len(slot_ok), len(true_positive)),
        "false_positives": [
            {
                "id": item.case_id,
                "question": item.question,
                "reason": item.reason,
                "metrics": item.predicted_metrics,
                "dimensions": item.predicted_dimensions,
            }
            for item in false_positive
        ],
        "false_negatives": [
            {
                "id": item.case_id,
                "question": item.question,
                "reason": item.reason,
            }
            for item in false_negative
        ],
        "slot_mismatches": [
            {
                "id": item.case_id,
                "question": item.question,
                "metrics": item.predicted_metrics,
                "dimensions": item.predicted_dimensions,
                "comparison": item.predicted_comparison,
                "filter": item.predicted_filter,
                "limit": item.predicted_limit,
            }
            for item in true_positive
            if not item.slot_ok
        ],
        "cases": [item.__dict__ for item in results],
    }
    return summary


def _markdown(summary: dict) -> str:
    lines = [
        "# 语义路由 Shadow 观测报告",
        "",
        f"- 样本总数：{summary['total']}",
        f"- 路由精确率：{summary['route_precision']:.2%}",
        f"- 路由召回率：{summary['route_recall']:.2%}",
        f"- 回退准确率：{summary['fallback_accuracy']:.2%}",
        f"- 总准确率：{summary['accuracy']:.2%}",
        f"- 编译成功率：{summary['compile_success_rate']:.2%}",
        f"- 槽位准确率：{summary['slot_accuracy']:.2%}",
        "",
        f"TP={summary['true_positive']} FP={summary['false_positive']} "
        f"FN={summary['false_negative']} TN={summary['true_negative']}",
        "",
        "## 误路由（应回退但被路由）",
        "",
    ]
    if summary["false_positives"]:
        for item in summary["false_positives"]:
            lines.append(f"- `{item['id']}` {item['question']} -> {item['reason']}")
    else:
        lines.append("- 无")
    lines.extend(["", "## 漏路由（应路由但回退）", ""])
    if summary["false_negatives"]:
        for item in summary["false_negatives"]:
            lines.append(f"- `{item['id']}` {item['question']} -> {item['reason']}")
    else:
        lines.append("- 无")
    lines.extend(["", "## 槽位不匹配", ""])
    if summary["slot_mismatches"]:
        for item in summary["slot_mismatches"]:
            lines.append(
                f"- `{item['id']}` {item['question']} -> metrics={item['metrics']} "
                f"dimensions={item['dimensions']} comparison={item['comparison']} "
                f"filter={item['filter']} limit={item['limit']}"
            )
    else:
        lines.append("- 无")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--golden", type=Path, default=ROOT / "eval" / "semantic_golden.jsonl")
    parser.add_argument("--catalogs", type=Path, default=ROOT / "semantic_catalogs")
    parser.add_argument("--json", type=Path, default=ROOT / "eval" / "shadow_report.json")
    parser.add_argument("--md", type=Path, default=ROOT / "eval" / "shadow_report.md")
    args = parser.parse_args()
    summary = evaluate(args.golden, args.catalogs)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    args.md.write_text(_markdown(summary), encoding="utf-8")
    printable = {key: value for key, value in summary.items() if key != "cases"}
    print(json.dumps(printable, ensure_ascii=False, indent=2))
    print(f"json={args.json}")
    print(f"md={args.md}")


if __name__ == "__main__":
    main()
