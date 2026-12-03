"""受限公式的解析、白名单校验与列限定。"""

from __future__ import annotations

import sqlglot
from sqlglot import exp

from semantic.errors import SemanticCompileError

_SAFE_NODES: tuple[type[exp.Expression], ...] = (
    exp.Column,
    exp.Identifier,
    exp.Literal,
    exp.Boolean,
    exp.Null,
    exp.Star,
    exp.Sum,
    exp.Avg,
    exp.Count,
    exp.Min,
    exp.Max,
    exp.Coalesce,
    exp.Nullif,
    exp.Case,
    exp.If,
    exp.Cast,
    exp.TryCast,
    exp.Substring,
    exp.Abs,
    exp.Round,
    exp.Distinct,
    exp.Add,
    exp.Sub,
    exp.Mul,
    exp.Div,
    exp.Mod,
    exp.Paren,
    exp.Neg,
    exp.EQ,
    exp.NEQ,
    exp.GT,
    exp.GTE,
    exp.LT,
    exp.LTE,
    exp.And,
    exp.Or,
    exp.Not,
    exp.In,
    exp.Between,
    exp.Is,
    exp.Like,
    exp.ILike,
    exp.Tuple,
    exp.DataType,
)

_FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Select,
    exp.Subquery,
    exp.Union,
    exp.Intersect,
    exp.Except,
    exp.Join,
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.Command,
    exp.Merge,
    exp.Window,
    exp.Anonymous,
)


def parse_expression(text: str, *, dialect: str) -> exp.Expression:
    """解析单个表达式；拒绝 SELECT、子查询与多语句。"""

    try:
        parsed = sqlglot.parse(text, read=dialect)
    except sqlglot.errors.ParseError as exc:
        raise SemanticCompileError(
            "SEMANTIC_EXPRESSION_INVALID",
            "表达式无法解析",
            details={"expression": text, "error": str(exc)},
        ) from exc
    if len(parsed) != 1 or parsed[0] is None:
        raise SemanticCompileError(
            "SEMANTIC_EXPRESSION_INVALID",
            "表达式必须且只能包含一个表达式",
            details={"expression": text},
        )
    expression = parsed[0]
    if isinstance(expression, _FORBIDDEN_NODES) or expression.find(
        *[node_type for node_type in _FORBIDDEN_NODES]
    ):
        raise SemanticCompileError(
            "SEMANTIC_EXPRESSION_FORBIDDEN",
            "表达式包含不允许的 SQL 结构",
            details={"expression": text},
        )
    return expression


def validate_expression(
    expression: exp.Expression,
    *,
    allowed_columns: set[str],
    table: str,
) -> None:
    """只允许白名单函数、运算符与真实列；防止公式变成任意 SQL。"""

    for node in expression.walk():
        if isinstance(node, _FORBIDDEN_NODES):
            raise SemanticCompileError(
                "SEMANTIC_EXPRESSION_FORBIDDEN",
                f"表达式包含不允许的节点: {type(node).__name__}",
            )
        if not isinstance(node, _SAFE_NODES):
            raise SemanticCompileError(
                "SEMANTIC_EXPRESSION_FORBIDDEN",
                f"表达式包含不允许的函数或语法: {type(node).__name__}",
            )
        if isinstance(node, exp.Column):
            name = node.name
            if name not in allowed_columns:
                raise SemanticCompileError(
                    "SEMANTIC_COLUMN_UNKNOWN",
                    f"表达式引用了未知字段: {name}",
                    details={"column": name, "table": table},
                )
            if node.table and node.table not in {table}:
                raise SemanticCompileError(
                    "SEMANTIC_COLUMN_UNKNOWN",
                    f"表达式引用了未知表: {node.table}",
                    details={"table": node.table},
                )


def qualify_columns(expression: exp.Expression, *, alias: str) -> exp.Expression:
    """把所有列限定到事实表别名，避免多表 join 时歧义。"""

    for column in expression.find_all(exp.Column):
        column.set("table", exp.to_identifier(alias))
    return expression
