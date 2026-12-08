"""P0-2 Context Pack：把语义问数所需上下文显式装配、排序、裁剪并检查覆盖。"""

from __future__ import annotations

import re

from contracts.datasources import SchemaSummaryRead
from contracts.semantic import (
    ContextBudget,
    ContextCoverage,
    ContextItem,
    ContextPack,
    DimensionDefinition,
    MetricDefinition,
    SemanticCatalog,
    SemanticParseResult,
)

_AUTHORITY_RANK = {"certified": 0, "curated": 1, "inferred": 2}
_KIND_RANK = {
    "metric": 0,
    "dimension": 1,
    "join": 2,
    "schema": 3,
    "glossary": 4,
    "evidence": 5,
    "warning": 6,
}
_DIMENSION_HINT = re.compile(r"(按|各|不同|哪个|哪些|全部|分组)")


def build_context_pack(
    question: str,
    catalog: SemanticCatalog,
    *,
    parsed: SemanticParseResult | None = None,
    schema: SchemaSummaryRead | None = None,
    max_tokens: int = 6_000,
) -> ContextPack:
    """构建一次问数的受控上下文；不调用模型、不执行 SQL。"""

    query = parsed.query if parsed is not None and parsed.matched else None
    metric_ids = query.metrics if query is not None else []
    dimension_ids = query.dimensions if query is not None else []
    metrics = {item.id: item for item in catalog.metrics}
    dimensions = {item.id: item for item in catalog.dimensions}
    selected_metrics = [metrics[item] for item in metric_ids if item in metrics]
    selected_dimensions = [dimensions[item] for item in dimension_ids if item in dimensions]
    time_dimension = (
        dimensions.get(catalog.model.time_dimension)
        if catalog.model.time_dimension is not None
        else None
    )

    items: list[ContextItem] = []
    for metric in selected_metrics:
        items.append(_metric_item(metric))
    for dimension in selected_dimensions:
        items.append(_dimension_item(dimension))
    if query is not None and query.time_range is not None and time_dimension is not None:
        if time_dimension.id not in dimension_ids:
            items.append(_dimension_item(time_dimension, score=0.95))
    for join in catalog.model.joins:
        items.append(
            ContextItem(
                id=f"join:{join.id}",
                kind="join",
                title=f"Join {join.from_table} → {join.to_table}",
                content=(
                    f"{join.from_table}.{join.from_column} = "
                    f"{join.to_table}.{join.to_column}；"
                    f"cardinality={join.cardinality}；type={join.join_type}"
                ),
                authority="curated",
                score=0.8,
                token_estimate=40,
                source="logical_model",
            )
        )
    items.append(_schema_item(catalog, schema, selected_dimensions))
    glossary = _glossary_item(selected_metrics, selected_dimensions)
    if glossary is not None:
        items.append(glossary)
    if query is not None and query.time_range is None:
        items.append(
            ContextItem(
                id="warning:no_time_range",
                kind="warning",
                title="未指定时间范围",
                content="本次问数未识别到时间范围，查询将覆盖数据源全部时间。",
                authority="inferred",
                score=0.5,
                token_estimate=24,
                source="context_builder",
            )
        )

    items.sort(
        key=lambda item: (
            -item.score,
            _AUTHORITY_RANK[item.authority],
            _KIND_RANK[item.kind],
            item.id,
        )
    )
    kept, dropped = _apply_budget(items, max_tokens)
    required_slots = ["metric"]
    if query is not None and query.comparison.type != "none":
        required_slots.append("time_range")
    if _DIMENSION_HINT.search(question) and not selected_dimensions:
        required_slots.append("dimension")
    resolved_slots: list[str] = []
    if metric_ids:
        resolved_slots.append("metric")
    if query is not None and query.time_range is not None:
        resolved_slots.append("time_range")
    if selected_dimensions:
        resolved_slots.append("dimension")
    if query is not None and query.filters:
        resolved_slots.append("filter")
    missing = [item for item in required_slots if item not in resolved_slots]
    warnings: list[str] = []
    if query is None:
        warnings.append("未命中认证指标，Context Pack 不包含指标卡")
    if query is not None and query.time_range is None:
        warnings.append("未指定时间范围，结果覆盖全部时间")
    if dropped:
        warnings.append(f"上下文按 {max_tokens} token 预算裁剪了 {len(dropped)} 条")

    slots: dict[str, str] = {}
    if metric_ids:
        slots["metric"] = ",".join(metric_ids)
    if dimension_ids:
        slots["dimension"] = ",".join(dimension_ids)
    if query is not None and query.time_range is not None:
        slots["time_range"] = f"{query.time_range.start}~{query.time_range.end}"
    if query is not None and query.filters:
        slots["filter"] = ",".join(f"{item.field}{item.op}{item.value}" for item in query.filters)
    if query is not None:
        slots["comparison"] = query.comparison.type

    used = sum(item.token_estimate for item in kept)
    return ContextPack(
        question=question,
        catalog_id=catalog.id,
        catalog_version=catalog.version,
        slots=slots,
        items=kept,
        budget=ContextBudget(
            max_tokens=max_tokens,
            used_tokens=used,
            dropped_items=len(dropped),
            trimmed=bool(dropped),
        ),
        coverage=ContextCoverage(
            required_slots=required_slots,
            resolved_slots=resolved_slots,
            missing_slots=missing,
            ready=not missing,
        ),
        trace=[
            *[
                f"kept:{item.kind}:{item.id} "
                f"score={item.score:.2f} tokens={item.token_estimate}"
                for item in kept
            ],
            *[f"dropped:{item.kind}:{item.id}" for item in dropped],
            f"coverage:{'ready' if not missing else 'missing=' + ','.join(missing)}",
        ],
        warnings=warnings,
    )


def _metric_item(metric: MetricDefinition) -> ContextItem:
    content = (
        f"定义：{metric.description or '未填写'}；公式：{metric.formula}；"
        f"格式：{metric.format}；负责人：{metric.owner or '未指定'}；版本：{metric.version}"
    )
    return ContextItem(
        id=f"metric:{metric.id}",
        kind="metric",
        title=metric.name,
        content=content,
        authority="certified",
        score=1.0,
        token_estimate=max(24, len(content) // 2),
        source="semantic_catalog",
    )


def _dimension_item(dimension: DimensionDefinition, *, score: float = 0.9) -> ContextItem:
    content = (
        f"定义：{dimension.description or '未填写'}；类型：{dimension.type}；"
        f"格式：{dimension.format}；同义词：{','.join(dimension.synonyms) or '无'}"
    )
    return ContextItem(
        id=f"dimension:{dimension.id}",
        kind="dimension",
        title=dimension.name,
        content=content,
        authority="certified",
        score=score,
        token_estimate=max(20, len(content) // 2),
        source="semantic_catalog",
    )


def _schema_item(
    catalog: SemanticCatalog,
    schema: SchemaSummaryRead | None,
    dimensions: list[DimensionDefinition],
) -> ContextItem:
    columns: set[str] = set(catalog.match_columns)
    for dimension in dimensions:
        if dimension.column:
            columns.add(dimension.column)
    if schema is not None:
        for table in schema.tables:
            if table.name == catalog.model.table:
                columns.update(column.name for column in table.columns)
    content = (
        f"表：{catalog.model.table}；时间维度：{catalog.model.time_dimension or '无'}；"
        f"字段：{', '.join(sorted(columns)) or '未声明'}"
    )
    return ContextItem(
        id="schema:fact_table",
        kind="schema",
        title="事实表 Schema",
        content=content,
        authority="inferred",
        score=0.7,
        token_estimate=max(24, len(content) // 2),
        source="schema",
    )


def _glossary_item(
    metrics: list[MetricDefinition],
    dimensions: list[DimensionDefinition],
) -> ContextItem | None:
    entries: list[str] = []
    for metric in metrics:
        entries.append(f"{metric.name}={','.join(metric.synonyms) or metric.name}")
    for dimension in dimensions:
        entries.append(f"{dimension.name}={','.join(dimension.synonyms) or dimension.name}")
    if not entries:
        return None
    content = "；".join(entries)
    return ContextItem(
        id="glossary:selected",
        kind="glossary",
        title="术语与同义词",
        content=content,
        authority="certified",
        score=0.6,
        token_estimate=max(16, len(content) // 2),
        source="semantic_catalog",
    )


def _apply_budget(
    items: list[ContextItem],
    max_tokens: int,
) -> tuple[list[ContextItem], list[ContextItem]]:
    kept: list[ContextItem] = []
    dropped: list[ContextItem] = []
    used = 0
    for item in items:
        remaining = max_tokens - used
        if remaining <= 0:
            dropped.append(item)
            continue
        if item.token_estimate <= remaining:
            kept.append(item)
            used += item.token_estimate
            continue
        if not kept:
            content = item.content[: max(32, remaining * 2)]
            trimmed = item.model_copy(
                update={
                    "content": content,
                    "token_estimate": max(8, len(content) // 2),
                }
            )
            kept.append(trimmed)
            used += trimmed.token_estimate
        else:
            dropped.append(item)
    return kept, dropped
