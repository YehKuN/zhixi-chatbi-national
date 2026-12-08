"""中文问题的确定性规则解析：只处理高频、可认证的问数句式。"""

from __future__ import annotations

import calendar
import re
from datetime import date

from contracts.semantic import (
    DimensionDefinition,
    MQLComparison,
    MQLFilter,
    MQLOrder,
    MQLQuery,
    MQLTimeRange,
    SemanticCatalog,
    SemanticParseResult,
)

_DIAGNOSTIC_MARKERS = (
    "为什么",
    "为何",
    "原因",
    "归因",
    "诊断",
    "驱动",
    "贡献",
    "下降",
    "上升",
    "变化",
    "预测",
    "建议",
    "报告",
    "总结",
)
_TREND_MARKERS = ("趋势", "走势", "按月", "月度")
_RANK_MARKERS = ("排名", "排行", "最高", "最大", "最多", "最低", "最小", "最少")


def parse_question(
    question: str,
    catalog: SemanticCatalog,
    *,
    today: date | None = None,
) -> SemanticParseResult:
    """只在高置信度时返回 MQL；诊断类、报告类问题交回 Agent。"""

    text = _normalize(question)
    if not text:
        return SemanticParseResult(question=question, matched=False, confidence=0, reason="空问题")
    if any(marker in text for marker in _DIAGNOSTIC_MARKERS):
        return SemanticParseResult(
            question=question,
            matched=False,
            confidence=0,
            reason="诊断或报告类问题交给 Agent/诊断引擎",
        )
    if "最近" not in text and len(re.findall(r"(?<!\d)\d{1,2}月", text)) > 1:
        return SemanticParseResult(
            question=question,
            matched=False,
            confidence=0,
            reason="多期对比需要 Agent 或诊断引擎，语义快路径暂不处理",
        )
    if "环比" in text and "同比" in text:
        return SemanticParseResult(
            question=question,
            matched=False,
            confidence=0,
            reason="同时要求环比与同比，语义快路径暂不处理",
        )
    unknown_dimension = _unknown_dimension_phrase(text, catalog)
    if unknown_dimension is not None:
        return SemanticParseResult(
            question=question,
            matched=False,
            confidence=0,
            reason=f"未认证维度: {unknown_dimension}",
        )

    metric_ids = _match_metrics(text, catalog)
    if not metric_ids:
        return SemanticParseResult(
            question=question,
            matched=False,
            confidence=0,
            reason="未命中认证指标",
        )

    dimension_ids, dimension_reason = _match_dimensions(text, catalog)
    time_range, time_reason = _match_time_range(text, catalog, today=today)
    comparison = _match_comparison(text)
    filters = _match_filters(text, catalog, dimension_ids)
    order, limit, rank_reason = _match_order(text, metric_ids)

    confidence = 0.5 + 0.25
    if time_range is not None:
        confidence += 0.1
    if dimension_ids:
        confidence += 0.1
    if order:
        confidence += 0.05
    confidence = min(confidence, 0.99)

    query = MQLQuery(
        metrics=metric_ids,
        dimensions=dimension_ids,
        filters=filters,
        time_range=time_range,
        comparison=MQLComparison(type=comparison),
        order=order,
        limit=limit,
    )
    reason_parts = [f"metric={','.join(metric_ids)}"]
    if dimension_ids:
        reason_parts.append(f"dimensions={','.join(dimension_ids)}")
    if time_reason:
        reason_parts.append(time_reason)
    if dimension_reason:
        reason_parts.append(dimension_reason)
    if rank_reason:
        reason_parts.append(rank_reason)
    return SemanticParseResult(
        question=question,
        matched=True,
        confidence=confidence,
        reason="; ".join(reason_parts),
        query=query,
        matched_metric_ids=metric_ids,
        matched_dimension_ids=dimension_ids,
    )


def _normalize(text: str) -> str:
    return re.sub(r"\s+", "", text.strip())


def _unknown_dimension_phrase(text: str, catalog: SemanticCatalog) -> str | None:
    """识别“按门店/各网点”这类未认证维度，避免静默退化成总值。"""

    labels = sorted(
        {
            label
            for dimension in catalog.dimensions
            for label in [dimension.name, *dimension.synonyms]
            if label
        },
        key=len,
        reverse=True,
    )
    for match in re.finditer(r"(?:按|各|分|不同)([\u4e00-\u9fa5A-Za-z0-9_]{1,16})", text):
        phrase = match.group(1)
        for part in re.split(r"[和与、及]", phrase):
            cleaned = re.sub(r"(拆分|分析|看|排名|排行|分布|维度|前\d+|top\d+)$", "", part)
            cleaned = cleaned.strip()
            if not cleaned:
                continue
            if any(cleaned.startswith(label) for label in labels):
                continue
            if cleaned in {"月", "季度", "年", "周", "日", "月份"}:
                continue
            return cleaned
    return None


def _match_metrics(text: str, catalog: SemanticCatalog) -> list[str]:
    candidates: list[tuple[str, str]] = []
    for metric in catalog.metrics:
        for label in [metric.name, *metric.synonyms]:
            if label:
                candidates.append((label, metric.id))
    candidates.sort(key=lambda item: (-len(item[0]), item[1]))
    matched: list[str] = []
    occupied: list[tuple[int, int]] = []
    for label, metric_id in candidates:
        if metric_id in matched:
            continue
        start = text.find(label)
        if start < 0:
            continue
        end = start + len(label)
        if any(not (end <= left or start >= right) for left, right in occupied):
            continue
        matched.append(metric_id)
        occupied.append((start, end))
        if len(matched) >= 3:
            break
    return matched


def _match_dimensions(text: str, catalog: SemanticCatalog) -> tuple[list[str], str]:
    matched: list[str] = []
    reasons: list[str] = []
    for dimension in catalog.dimensions:
        labels = [dimension.name, *dimension.synonyms]
        if (
            dimension.type == "time"
            and dimension.id == catalog.model.time_dimension
            and any(marker in text for marker in _TREND_MARKERS)
        ):
            matched.append(dimension.id)
            reasons.append(f"trend={dimension.id}")
            continue
        for label in labels:
            if not label:
                continue
            if any(
                pattern in text
                for pattern in (
                    f"按{label}",
                    f"按照{label}",
                    f"各{label}",
                    f"分{label}",
                    f"不同{label}",
                    f"{label}维度",
                    f"{label}分布",
                    f"{label}排名",
                    f"{label}排行",
                    f"个{label}",
                    f"和{label}",
                    f"与{label}",
                    f"、{label}",
                    f"及{label}",
                    f"哪个{label}",
                    f"哪些{label}",
                    f"全部{label}",
                )
            ):
                matched.append(dimension.id)
                reasons.append(f"dimension={dimension.id}")
                break
    deduped = list(dict.fromkeys(matched))
    return deduped[:5], "; ".join(reasons)


def _match_time_range(
    text: str,
    catalog: SemanticCatalog,
    *,
    today: date | None,
) -> tuple[MQLTimeRange | None, str]:
    current = today or date.today()
    time_dimension = _time_dimension(catalog)
    fmt = time_dimension.format if time_dimension is not None else "month"

    match = re.search(r"(20\d{2})年(\d{1,2})月", text) or re.search(
        r"(20\d{2})[-/](\d{1,2})", text
    )
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        return _time_range_for_month(year, month, fmt), f"time={year:04d}-{month:02d}"

    if "本月" in text or "这个月" in text:
        return _time_range_for_month(current.year, current.month, fmt), "time=本月"
    if "上月" in text or "上个月" in text:
        year, month = _shift_month(current.year, current.month, -1)
        return _time_range_for_month(year, month, fmt), "time=上月"
    if "今年" in text:
        return _time_range_for_year(current.year, fmt), f"time={current.year}"
    if "去年" in text:
        return _time_range_for_year(current.year - 1, fmt), f"time={current.year - 1}"

    recent = re.search(r"最近(\d{1,2})个月", text)
    if recent:
        months = max(1, min(int(recent.group(1)), 36))
        start_year, start_month = _shift_month(current.year, current.month, -(months - 1))
        return MQLTimeRange(
            start=_month_value(start_year, start_month, fmt, end=False),
            end=_month_value(current.year, current.month, fmt, end=True),
            grain="month",
        ), f"time=最近{months}个月"

    month_only = re.search(r"(\d{1,2})月", text)
    if month_only:
        month = int(month_only.group(1))
        if 1 <= month <= 12:
            return _time_range_for_month(current.year, month, fmt), f"time={month}月"
    return None, ""


def _match_comparison(text: str) -> str:
    if "同比" in text:
        return "yoy"
    if "环比" in text:
        return "mom"
    return "none"


def _match_filters(
    text: str,
    catalog: SemanticCatalog,
    selected_dimensions: list[str],
) -> list[MQLFilter]:
    filters: list[MQLFilter] = []
    for dimension in catalog.dimensions:
        if dimension.id in selected_dimensions:
            continue
        labels = [dimension.name, *dimension.synonyms]
        for label in labels:
            if not label:
                continue
            match = re.search(
                rf"{re.escape(label)}(?:是|为|=|:|：)([^\s，,。；;的]+)",
                text,
            )
            if match:
                filters.append(MQLFilter(field=dimension.id, op="=", value=match.group(1)))
                break
    return filters


def _match_order(
    text: str,
    metric_ids: list[str],
) -> tuple[list[MQLOrder], int, str]:
    limit = 100
    ranked = any(marker in text for marker in _RANK_MARKERS)
    if ranked:
        limit = 10
    match = re.search(r"(?:前|top)(\d{1,3})", text)
    if match:
        limit = max(1, min(int(match.group(1)), 500))
        ranked = True
    if not ranked:
        return [], limit, ""
    direction = "asc" if any(marker in text for marker in ("最低", "最小", "最少")) else "desc"
    return [MQLOrder(field=metric_ids[0], direction=direction)], limit, "ranked"


def _time_dimension(catalog: SemanticCatalog) -> DimensionDefinition | None:
    if catalog.model.time_dimension is None:
        return None
    return next(
        (item for item in catalog.dimensions if item.id == catalog.model.time_dimension),
        None,
    )


def _time_range_for_month(year: int, month: int, fmt: str) -> MQLTimeRange:
    return MQLTimeRange(
        start=_month_value(year, month, fmt, end=False),
        end=_month_value(year, month, fmt, end=True),
        grain="month",
    )


def _time_range_for_year(year: int, fmt: str) -> MQLTimeRange:
    if fmt == "year":
        return MQLTimeRange(start=f"{year:04d}", end=f"{year:04d}", grain="year")
    if fmt == "date":
        return MQLTimeRange(
            start=f"{year:04d}-01-01",
            end=f"{year:04d}-12-31",
            grain="month",
        )
    return MQLTimeRange(start=f"{year:04d}-01", end=f"{year:04d}-12", grain="month")


def _month_value(year: int, month: int, fmt: str, *, end: bool) -> str | int:
    if fmt == "integer":
        return month
    if fmt == "date":
        day = calendar.monthrange(year, month)[1] if end else 1
        return f"{year:04d}-{month:02d}-{day:02d}"
    return f"{year:04d}-{month:02d}"


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def month_bounds(value: str | int) -> tuple[date, date] | None:
    """把 YYYY-MM 或月份序号转成自然月边界；供格式化与测试复用。"""

    if isinstance(value, int):
        return None
    text = str(value)
    if len(text) != 7:
        return None
    try:
        year, month = (int(part) for part in text.split("-"))
    except ValueError:
        return None
    last = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)
