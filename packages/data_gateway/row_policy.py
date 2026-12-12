"""行级访问策略：受限表达式的校验、规范化与 SQL 注入。

策略表达式只允许对单表列做比较、IN、BETWEEN、LIKE 与逻辑组合，
不允许子查询、聚合、窗口函数或任意函数调用，避免策略本身成为注入面。
"""

from __future__ import annotations

from collections.abc import Mapping

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

_MAX_FILTER_LENGTH = 500
_ALLOWED_EXPRESSIONS = (
    exp.Column,
    exp.Literal,
    exp.Null,
    exp.Boolean,
    exp.And,
    exp.Or,
    exp.Not,
    exp.Paren,
    exp.EQ,
    exp.NEQ,
    exp.GT,
    exp.GTE,
    exp.LT,
    exp.LTE,
    exp.In,
    exp.Between,
    exp.Like,
    exp.ILike,
    exp.Is,
    exp.Tuple,
)


class RowPolicyError(ValueError):
    """策略表达式不合法或无法安全注入时的稳定错误。"""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def normalize_where_expression(expression: str, dialect: str) -> str:
    """校验并规范化策略表达式；空表达式表示不限制。"""

    cleaned = expression.strip()
    if not cleaned:
        return ""
    if len(cleaned) > _MAX_FILTER_LENGTH:
        raise RowPolicyError("行级过滤表达式过长")
    if ";" in cleaned:
        raise RowPolicyError("行级过滤不允许包含分号")
    try:
        parsed = sqlglot.parse_one(f"SELECT 1 WHERE {cleaned}", read=dialect)
    except ParseError as exc:
        raise RowPolicyError("行级过滤表达式无法解析") from exc
    where = parsed.args.get("where")
    if where is None:
        raise RowPolicyError("行级过滤表达式无法解析")
    condition = where.this
    _ensure_allowed(condition)
    return condition.sql(dialect=dialect)


def _ensure_allowed(node: exp.Expression) -> None:
    for item in node.walk():
        if isinstance(item, exp.Identifier):
            continue
        if isinstance(item, _ALLOWED_EXPRESSIONS):
            continue
        raise RowPolicyError("行级过滤只允许列比较、IN、BETWEEN、LIKE 与逻辑组合")


def validate_filter_columns(
    expression: str,
    *,
    dialect: str,
    columns: list[str],
    table_name: str,
) -> None:
    """策略引用的列必须真实存在，且只能指向策略声明的表。"""

    parsed = sqlglot.parse_one(expression, read=dialect)
    allowed = {column.casefold(): column for column in columns}
    for column in parsed.find_all(exp.Column):
        qualifier = column.table
        if qualifier and qualifier.casefold() != table_name.casefold():
            raise RowPolicyError("行级过滤只能引用策略表自身的列")
        if column.name.casefold() not in allowed:
            raise RowPolicyError(f"行级过滤引用了不存在的列：{column.name}")


def apply_row_filters(
    sql: str,
    *,
    dialect: str,
    filters: Mapping[str, str],
) -> str:
    """把策略条件注入顶层 FROM/JOIN 的对应表；无法安全注入时拒绝执行。"""

    if not filters:
        return sql
    try:
        parsed = sqlglot.parse_one(sql, read=dialect)
    except ParseError as exc:
        raise RowPolicyError("查询无法解析，不能应用行级策略") from exc
    if not isinstance(parsed, exp.Select):
        raise RowPolicyError("行级策略只支持 SELECT 查询")
    conditions: list[exp.Expression] = []
    matched: set[str] = set()
    for table in _top_level_tables(parsed):
        name = table.name
        if not name:
            continue
        filter_sql = _lookup_filter(filters, name)
        if filter_sql is None:
            continue
        matched.add(name.casefold())
        condition = _parse_condition(filter_sql, dialect)
        alias = table.alias
        if alias:
            condition = _qualify(condition, alias)
        conditions.append(condition)
    unresolved = [name for name in filters if name.casefold() not in matched]
    if unresolved and _references_any_table(parsed, unresolved):
        raise RowPolicyError("行级策略只支持对顶层数据表过滤，请改写查询或联系管理员")
    if not conditions:
        return sql
    combined = conditions[0]
    for condition in conditions[1:]:
        combined = exp.and_(combined, condition)
    parsed.where(combined, copy=False)
    return parsed.sql(dialect=dialect)


def _lookup_filter(filters: Mapping[str, str], name: str) -> str | None:
    for filter_table, filter_sql in filters.items():
        if filter_table.casefold() == name.casefold():
            return filter_sql
    return None


def _parse_condition(filter_sql: str, dialect: str) -> exp.Expression:
    parsed = sqlglot.parse_one(f"SELECT 1 WHERE {filter_sql}", read=dialect)
    where = parsed.args.get("where")
    if where is None:
        raise RowPolicyError("行级过滤表达式无法解析")
    return where.this.copy()


def _qualify(node: exp.Expression, alias: str) -> exp.Expression:
    for column in node.find_all(exp.Column):
        if not column.table:
            column.set("table", exp.to_identifier(alias))
    return node


def _top_level_tables(select: exp.Select) -> list[exp.Table]:
    tables: list[exp.Table] = []
    # sqlglot 30 起 FROM 使用 from_ 键，旧版本使用 from；两种都兼容。
    from_source = select.args.get("from") or select.args.get("from_")
    if from_source is not None:
        target = from_source.this if isinstance(from_source, exp.From) else from_source
        if isinstance(target, exp.Table):
            tables.append(target)
    for join in select.args.get("joins") or []:
        if isinstance(join.this, exp.Table):
            tables.append(join.this)
    return tables


def _references_any_table(select: exp.Select, table_names: list[str]) -> bool:
    wanted = {name.casefold() for name in table_names}
    return any(table.name.casefold() in wanted for table in select.find_all(exp.Table))
