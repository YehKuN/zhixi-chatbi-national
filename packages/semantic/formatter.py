"""把语义查询结果格式化为业务可读的 Markdown 答案。"""

from __future__ import annotations

from contracts.semantic import DimensionExplanation, MetricExplanation, SemanticQueryRead

_PERIOD_LABEL = {"current": "本期", "previous": "上期"}
_MAX_TABLE_ROWS = 20


def format_semantic_answer(result: SemanticQueryRead) -> str:
    """答案只陈述查询事实与口径，不生成因果结论。"""

    metric_by_id = {item.id: item for item in result.explanation.metrics}
    dimension_by_id = {item.id: item for item in result.explanation.dimensions}
    metric_ids = [item.id for item in result.explanation.metrics]
    dimension_ids = [item.id for item in result.explanation.dimensions]
    has_period = "__period" in result.columns
    lines: list[str] = []

    if len(result.rows) == 1 and len(metric_ids) == 1 and not dimension_ids and not has_period:
        row = result.rows[0]
        value = _format_value(
            _cell(row, result.columns, metric_ids[0]),
            metric_by_id[metric_ids[0]],
        )
        scope = _scope_label(result)
        lines.append(f"{scope}{metric_by_id[metric_ids[0]].name}为 **{value}**。")
    else:
        scope = _scope_label(result)
        lines.append(f"{scope}查询结果如下（共 {result.row_count} 行）：")
        lines.append("")
        lines.append(_markdown_table(result, metric_by_id, dimension_by_id))
        if result.row_count > _MAX_TABLE_ROWS:
            lines.append("")
            lines.append(f"仅展示前 {_MAX_TABLE_ROWS} 行，完整结果请导出数据。")

    lines.append("")
    lines.append("**口径与证据**")
    for metric in result.explanation.metrics:
        definition = metric.definition or "未填写业务定义"
        lines.append(f"- 指标：{metric.name}；口径：{definition}；公式：`{metric.formula}`")
    if result.explanation.time_range is not None:
        time_range = result.explanation.time_range
        lines.append(f"- 时间：{time_range.start} 至 {time_range.end}")
    if result.explanation.comparison != "none":
        lines.append(f"- 对比：{'环比' if result.explanation.comparison == 'mom' else '同比'}")
    lines.append(f"- SQL 审计号：`{result.audit_log_id}`")
    lines.append(f"- 返回行数：{result.row_count}")
    lines.append(f"- 语义目录：`{result.catalog_id}` v{result.catalog_version}")
    return "\n".join(lines)


def _markdown_table(
    result: SemanticQueryRead,
    metric_by_id: dict[str, MetricExplanation],
    dimension_by_id: dict[str, DimensionExplanation],
) -> str:
    headers = [_header(item, metric_by_id, dimension_by_id) for item in result.columns]
    align = ["---" for _ in headers]
    for index, column in enumerate(result.columns):
        if column in metric_by_id:
            align[index] = "---:"
    rows = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(align) + " |",
    ]
    for row in result.rows[:_MAX_TABLE_ROWS]:
        cells: list[str] = []
        for column, value in zip(result.columns, row, strict=False):
            if column in metric_by_id:
                cells.append(_format_value(value, metric_by_id[column]))
            elif column == "__period":
                cells.append(_PERIOD_LABEL.get(str(value), str(value)))
            else:
                cells.append(_escape(str(value) if value is not None else "—"))
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def _header(
    column: str,
    metric_by_id: dict[str, MetricExplanation],
    dimension_by_id: dict[str, DimensionExplanation],
) -> str:
    if column in metric_by_id:
        return _escape(metric_by_id[column].name)
    if column in dimension_by_id:
        return _escape(dimension_by_id[column].name)
    if column == "__period":
        return "期间"
    return _escape(column)


def _format_value(value: object, metric: MetricExplanation) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _escape(str(value))
    if metric.format == "percent":
        return f"{number * 100:,.{metric.decimals}f}%"
    if metric.format == "currency":
        unit = metric.unit or "元"
        return f"{number:,.{metric.decimals}f} {unit}".strip()
    if metric.format == "integer":
        return f"{number:,.0f}"
    return f"{number:,.{metric.decimals}f}"


def _scope_label(result: SemanticQueryRead) -> str:
    time_range = result.explanation.time_range
    if time_range is None:
        return ""
    if time_range.start == time_range.end:
        return f"{time_range.start} "
    return f"{time_range.start} 至 {time_range.end} "


def _cell(row: list[object], columns: list[str], column: str) -> object:
    try:
        return row[columns.index(column)]
    except ValueError:
        return None


def _escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")
