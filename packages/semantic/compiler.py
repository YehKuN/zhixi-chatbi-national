"""MQL 到只读 SQL 的确定性编译。"""

from __future__ import annotations

import calendar
from datetime import date

from contracts.datasources import SchemaSummaryRead
from contracts.semantic import (
    CompiledSemanticQuery,
    DimensionDefinition,
    DimensionExplanation,
    LogicalModel,
    MetricDefinition,
    MetricExplanation,
    MQLFilter,
    MQLOrder,
    MQLQuery,
    MQLTimeRange,
    SemanticCatalog,
    SemanticExplanation,
)
from sqlglot import exp

from semantic.errors import SemanticCompileError, SemanticValidationError
from semantic.expressions import parse_expression, qualify_columns, validate_expression

_ALIAS = "t"
_PERIOD_ALIAS = "__period"


def compile_semantic_query(
    catalog: SemanticCatalog,
    mql: MQLQuery,
    *,
    dialect: str,
    schema: SchemaSummaryRead,
    today: date | None = None,
) -> CompiledSemanticQuery:
    """把 MQL 编译成单条只读 SQL；任何未知字段或未认证指标都拒绝。"""

    _validate_mql(catalog, mql)
    table_columns = _table_columns(schema)
    model = catalog.model
    if model.table not in table_columns:
        raise SemanticCompileError(
            "SEMANTIC_TABLE_UNKNOWN",
            f"数据源中不存在语义目录表: {model.table}",
        )
    for join in model.joins:
        if join.from_table != model.table or join.to_table not in table_columns:
            raise SemanticCompileError(
                "SEMANTIC_JOIN_UNSUPPORTED",
                "当前语义编译器只支持事实表到维表的单跳 join",
                details={"join_id": join.id},
            )

    metrics = {item.id: item for item in catalog.metrics}
    dimensions = {item.id: item for item in catalog.dimensions}
    selected_metrics = [metrics[item] for item in mql.metrics]
    selected_dimensions = [dimensions[item] for item in mql.dimensions]

    select_expressions: list[exp.Expression] = []
    group_expressions: list[exp.Expression] = []
    for metric in selected_metrics:
        expression = _metric_expression(metric, model, table_columns, dialect)
        select_expressions.append(exp.alias_(expression, metric.id, quoted=True))

    for dimension in selected_dimensions:
        expression = _dimension_expression(dimension, model, table_columns, dialect)
        select_expressions.append(exp.alias_(expression.copy(), dimension.id, quoted=True))
        group_expressions.append(expression)

    time_dimension = _time_dimension(catalog)
    time_expression: exp.Expression | None = None
    if mql.time_range is not None:
        if time_dimension is None:
            raise SemanticValidationError(
                "SEMANTIC_TIME_UNSUPPORTED",
                "当前语义目录没有声明时间维度",
            )
        time_expression = _dimension_expression(time_dimension, model, table_columns, dialect)

    period_expression: exp.Expression | None = None
    where_expression: exp.Expression | None = None
    if mql.time_range is not None and time_expression is not None:
        where_expression = _time_predicate(
            time_expression,
            mql.time_range,
            time_dimension.format if time_dimension is not None else "text",
        )
        if mql.comparison.type != "none":
            if time_dimension is None:
                raise SemanticValidationError(
                    "SEMANTIC_COMPARISON_UNSUPPORTED",
                    "对比查询缺少时间维度",
                )
            previous = _previous_range(mql.time_range, mql.comparison.type, time_dimension)
            period_expression = _period_case(
                time_expression.copy(),
                mql.time_range,
                time_dimension.format,
            )
            select_expressions.append(
                exp.alias_(period_expression, _PERIOD_ALIAS, quoted=True)
            )
            group_expressions.append(period_expression)
            where_expression = _combined_range_predicate(
                time_expression, previous, mql.time_range, time_dimension.format
            )

    if mql.filters:
        filter_expression = _filter_expression(
            mql.filters, dimensions, model, table_columns, dialect
        )
        where_expression = (
            filter_expression
            if where_expression is None
            else exp.and_(where_expression, filter_expression)
        )

    query = exp.select(*select_expressions).from_(
        exp.to_table(model.table).as_(_ALIAS)
    )
    for join in model.joins:
        query = query.join(
            exp.to_table(join.to_table).as_(join.to_table),
            on=exp.EQ(
                this=exp.column(join.from_column, table=_ALIAS),
                expression=exp.column(join.to_column, table=join.to_table),
            ),
            join_type=join.join_type,
        )
    if where_expression is not None:
        query = query.where(where_expression)
    if group_expressions:
        query = query.group_by(*group_expressions)

    order_expressions = _order_expressions(mql.order, mql)
    if order_expressions:
        query = query.order_by(*order_expressions)
    elif selected_dimensions:
        query = query.order_by(*[exp.column(item.id) for item in selected_dimensions])
    query = query.limit(mql.limit)

    return CompiledSemanticQuery(
        catalog_id=catalog.id,
        catalog_version=catalog.version,
        dialect=dialect,
        sql=query.sql(dialect=dialect),
        mql=mql,
        explanation=SemanticExplanation(
            metrics=[
                MetricExplanation(
                    id=item.id,
                    name=item.name,
                    definition=item.description,
                    formula=item.formula,
                    format=item.format,
                    decimals=item.decimals,
                    unit=item.unit,
                    owner=item.owner,
                )
                for item in selected_metrics
            ],
            dimensions=[
                DimensionExplanation(
                    id=item.id,
                    name=item.name,
                    type=item.type,
                    format=item.format,
                )
                for item in selected_dimensions
            ],
            time_dimension=time_dimension.id if time_dimension is not None else None,
            time_range=mql.time_range,
            comparison=mql.comparison.type,
        ),
    )


def _validate_mql(catalog: SemanticCatalog, mql: MQLQuery) -> None:
    metrics = {item.id: item for item in catalog.metrics}
    dimensions = {item.id: item for item in catalog.dimensions}
    unknown_metrics = [item for item in mql.metrics if item not in metrics]
    if unknown_metrics:
        raise SemanticValidationError(
            "SEMANTIC_METRIC_UNKNOWN",
            f"未认证指标: {', '.join(unknown_metrics)}",
            details={"metrics": unknown_metrics},
        )
    unknown_dimensions = [item for item in mql.dimensions if item not in dimensions]
    if unknown_dimensions:
        raise SemanticValidationError(
            "SEMANTIC_DIMENSION_UNKNOWN",
            f"未知维度: {', '.join(unknown_dimensions)}",
            details={"dimensions": unknown_dimensions},
        )
    for metric_id in mql.metrics:
        metric = metrics[metric_id]
        if not metric.certified:
            raise SemanticValidationError(
                "SEMANTIC_METRIC_NOT_CERTIFIED",
                f"指标尚未认证: {metric_id}",
            )
        if metric.dimensions:
            blocked = [item for item in mql.dimensions if item not in metric.dimensions]
            if blocked:
                raise SemanticValidationError(
                    "SEMANTIC_DIMENSION_NOT_ALLOWED",
                    f"指标 {metric_id} 不支持维度: {', '.join(blocked)}",
                    details={"metric": metric_id, "dimensions": blocked},
                )
    known_fields = set(metrics) | set(dimensions)
    for order in mql.order:
        if order.field not in known_fields and order.field != _PERIOD_ALIAS:
            raise SemanticValidationError(
                "SEMANTIC_ORDER_UNKNOWN",
                f"排序字段未知: {order.field}",
            )
    for item in mql.filters:
        if item.field not in dimensions:
            raise SemanticValidationError(
                "SEMANTIC_FILTER_UNKNOWN",
                f"筛选维度未知: {item.field}",
            )
    if mql.comparison.type != "none" and mql.time_range is None:
        raise SemanticValidationError(
            "SEMANTIC_COMPARISON_UNSUPPORTED",
            "对比查询必须提供时间范围",
        )


def _table_columns(schema: SchemaSummaryRead) -> dict[str, set[str]]:
    return {
        table.name: {column.name for column in table.columns}
        for table in schema.tables
    }


def _time_dimension(catalog: SemanticCatalog) -> DimensionDefinition | None:
    if catalog.model.time_dimension is None:
        return None
    for dimension in catalog.dimensions:
        if dimension.id == catalog.model.time_dimension:
            return dimension
    return None


def _table_alias(model: LogicalModel, table: str | None) -> str:
    if table is None or table == model.table:
        return _ALIAS
    return table


def _metric_expression(
    metric: MetricDefinition,
    model: LogicalModel,
    table_columns: dict[str, set[str]],
    dialect: str,
) -> exp.Expression:
    table = metric.table or model.table
    alias = _table_alias(model, metric.table)
    if table not in table_columns:
        raise SemanticCompileError(
            "SEMANTIC_TABLE_UNKNOWN",
            f"指标 {metric.id} 引用了未知表: {table}",
        )
    expression = parse_expression(metric.formula, dialect=dialect)
    validate_expression(expression, allowed_columns=table_columns[table], table=table)
    return qualify_columns(expression, alias=alias)


def _dimension_expression(
    dimension: DimensionDefinition,
    model: LogicalModel,
    table_columns: dict[str, set[str]],
    dialect: str,
) -> exp.Expression:
    table = dimension.table or model.table
    alias = _table_alias(model, dimension.table)
    if table not in table_columns:
        raise SemanticCompileError(
            "SEMANTIC_TABLE_UNKNOWN",
            f"维度 {dimension.id} 引用了未知表: {table}",
        )
    if dimension.expression:
        expression = parse_expression(dimension.expression, dialect=dialect)
        validate_expression(expression, allowed_columns=table_columns[table], table=table)
        return qualify_columns(expression, alias=alias)
    assert dimension.column is not None
    if dimension.column not in table_columns[table]:
        raise SemanticCompileError(
            "SEMANTIC_COLUMN_UNKNOWN",
            f"维度 {dimension.id} 引用了未知字段: {dimension.column}",
        )
    return exp.column(dimension.column, table=alias)


def _time_predicate(
    time_expression: exp.Expression,
    time_range: MQLTimeRange,
    fmt: str,
    *,
    previous: tuple[str | int | None, str | int | None] | None = None,
) -> exp.Expression:
    start, end = previous if previous is not None else (time_range.start, time_range.end)
    if start is None and end is None:
        raise SemanticValidationError("SEMANTIC_TIME_UNSUPPORTED", "时间范围为空")
    predicates: list[exp.Expression] = []
    if start is not None:
        predicates.append(
            exp.GTE(
                this=time_expression.copy(),
                expression=_time_literal(start, fmt, end_of_range=False),
            )
        )
    if end is not None:
        predicates.append(
            exp.LTE(
                this=time_expression.copy(),
                expression=_time_literal(end, fmt, end_of_range=True),
            )
        )
    if len(predicates) == 1:
        return predicates[0]
    return exp.and_(*predicates)


def _combined_range_predicate(
    time_expression: exp.Expression,
    previous: tuple[str | int | None, str | int | None],
    current: MQLTimeRange,
    fmt: str,
) -> exp.Expression:
    prev_start, _ = previous
    current_start, current_end = current.start, current.end
    predicates: list[exp.Expression] = []
    if prev_start is not None:
        predicates.append(
            exp.GTE(
                this=time_expression.copy(),
                expression=_time_literal(prev_start, fmt, end_of_range=False),
            )
        )
    if current_end is not None:
        predicates.append(
            exp.LTE(
                this=time_expression.copy(),
                expression=_time_literal(current_end, fmt, end_of_range=True),
            )
        )
    elif current_start is not None:
        predicates.append(
            exp.GTE(
                this=time_expression.copy(),
                expression=_time_literal(current_start, fmt, end_of_range=False),
            )
        )
    return predicates[0] if len(predicates) == 1 else exp.and_(*predicates)


def _period_case(
    time_expression: exp.Expression,
    time_range: MQLTimeRange,
    fmt: str,
) -> exp.Expression:
    if time_range.start is None or time_range.end is None:
        raise SemanticValidationError(
            "SEMANTIC_COMPARISON_UNSUPPORTED",
            "对比查询需要完整时间范围",
        )
    inside = exp.and_(
        exp.GTE(
            this=time_expression.copy(),
            expression=_time_literal(time_range.start, fmt, end_of_range=False),
        ),
        exp.LTE(
            this=time_expression.copy(),
            expression=_time_literal(time_range.end, fmt, end_of_range=True),
        ),
    )
    return exp.Case(
        ifs=[exp.If(this=inside, true=exp.Literal.string("current"))],
        default=exp.Literal.string("previous"),
    )


def _previous_range(
    time_range: MQLTimeRange,
    comparison: str,
    time_dimension: DimensionDefinition,
) -> tuple[str | int | None, str | int | None]:
    if time_range.start is None or time_range.end is None:
        raise SemanticValidationError(
            "SEMANTIC_COMPARISON_UNSUPPORTED",
            "对比查询需要完整时间范围",
        )
    if time_dimension.format == "integer":
        if comparison == "yoy":
            raise SemanticValidationError(
                "SEMANTIC_COMPARISON_UNSUPPORTED",
                "月份序号维度不支持同比",
            )
        start = _month_number(time_range.start)
        end = _month_number(time_range.end)
        if start is None or end is None:
            raise SemanticValidationError("SEMANTIC_TIME_UNSUPPORTED", "无法识别月份")
        return max(1, start - 1), max(1, end - 1)
    if time_dimension.format in {"month", "date"}:
        start = _shift_month(time_range.start, -1 if comparison == "mom" else -12)
        end = _shift_month(time_range.end, -1 if comparison == "mom" else -12)
        return start, end
    if time_dimension.format == "year":
        start = _shift_year(time_range.start, -1)
        end = _shift_year(time_range.end, -1)
        return start, end
    raise SemanticValidationError(
        "SEMANTIC_COMPARISON_UNSUPPORTED",
        "当前时间格式不支持环比或同比",
    )


def _time_literal(value: str | int, fmt: str, *, end_of_range: bool) -> exp.Expression:
    if isinstance(value, int):
        return exp.Literal.number(value)
    text = str(value).strip()
    if fmt == "date":
        if len(text) == 7:
            year, month = text.split("-")
            day = calendar.monthrange(int(year), int(month))[1] if end_of_range else 1
            text = f"{text}-{day:02d}"
        return exp.Literal.string(text)
    if fmt == "integer":
        number = _month_number(text)
        if number is None:
            raise SemanticValidationError("SEMANTIC_TIME_UNSUPPORTED", f"无法识别月份: {text}")
        return exp.Literal.number(number)
    if fmt == "year":
        return exp.Literal.string(text[:4])
    return exp.Literal.string(text)


def _month_number(value: str | int) -> int | None:
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if "-" in text:
        text = text.rsplit("-", 1)[-1]
    try:
        number = int(text)
    except ValueError:
        return None
    return number if 1 <= number <= 12 else None


def _shift_month(value: str | int, delta: int) -> str:
    text = str(value)
    if len(text) == 7:
        year, month = (int(part) for part in text.split("-"))
        index = year * 12 + (month - 1) + delta
        return f"{index // 12:04d}-{index % 12 + 1:02d}"
    if len(text) == 10:
        year, month, day = (int(part) for part in text.split("-"))
        index = year * 12 + (month - 1) + delta
        last_day = calendar.monthrange(index // 12, index % 12 + 1)[1]
        return f"{index // 12:04d}-{index % 12 + 1:02d}-{min(day, last_day):02d}"
    if len(text) == 4 and text.isdigit():
        return f"{int(text) + delta // 12:04d}"
    raise SemanticValidationError("SEMANTIC_TIME_UNSUPPORTED", f"无法识别时间: {text}")


def _shift_year(value: str | int, delta: int) -> str:
    text = str(value)
    if len(text) >= 4 and text[:4].isdigit():
        return f"{int(text[:4]) + delta:04d}"
    raise SemanticValidationError("SEMANTIC_TIME_UNSUPPORTED", f"无法识别年份: {text}")


def _filter_expression(
    filters: list[MQLFilter],
    dimensions: dict[str, DimensionDefinition],
    model: LogicalModel,
    table_columns: dict[str, set[str]],
    dialect: str,
) -> exp.Expression:
    predicates: list[exp.Expression] = []
    for item in filters:
        dimension = dimensions[item.field]
        expression = _dimension_expression(dimension, model, table_columns, dialect)
        if item.op == "=":
            predicates.append(exp.EQ(this=expression, expression=_value_expression(item.value)))
        elif item.op == "!=":
            predicates.append(exp.NEQ(this=expression, expression=_value_expression(item.value)))
        elif item.op == ">":
            predicates.append(exp.GT(this=expression, expression=_value_expression(item.value)))
        elif item.op == ">=":
            predicates.append(exp.GTE(this=expression, expression=_value_expression(item.value)))
        elif item.op == "<":
            predicates.append(exp.LT(this=expression, expression=_value_expression(item.value)))
        elif item.op == "<=":
            predicates.append(exp.LTE(this=expression, expression=_value_expression(item.value)))
        elif item.op == "in":
            predicates.append(_in_expression(expression, item.value, negate=False))
        elif item.op == "not_in":
            predicates.append(_in_expression(expression, item.value, negate=True))
        elif item.op == "between":
            assert isinstance(item.value, list) and len(item.value) == 2
            predicates.append(
                exp.Between(
                    this=expression,
                    low=_value_expression(item.value[0]),
                    high=_value_expression(item.value[1]),
                )
            )
    return predicates[0] if len(predicates) == 1 else exp.and_(*predicates)


def _in_expression(
    expression: exp.Expression,
    value: object,
    *,
    negate: bool,
) -> exp.Expression:
    assert isinstance(value, list)
    in_expression = exp.In(
        this=expression,
        expressions=[_value_expression(item) for item in value],
    )
    return exp.Not(this=in_expression) if negate else in_expression


def _value_expression(value: object) -> exp.Expression:
    if isinstance(value, bool):
        return exp.Boolean(this=value)
    if isinstance(value, (int, float)):
        return exp.Literal.number(value)
    if isinstance(value, str):
        return exp.Literal.string(value)
    raise SemanticValidationError("SEMANTIC_FILTER_UNKNOWN", "筛选值类型不支持")


def _order_expressions(orders: list[MQLOrder], mql: MQLQuery) -> list[exp.Expression]:
    expressions: list[exp.Expression] = []
    for item in orders:
        expressions.append(
            exp.Ordered(this=exp.column(item.field), desc=item.direction == "desc")
        )
    if not expressions and len(mql.metrics) == 1 and mql.dimensions:
        expressions.append(exp.Ordered(this=exp.column(mql.metrics[0]), desc=True))
    return expressions
