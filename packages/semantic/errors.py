"""统一语义内核的稳定错误。"""

from __future__ import annotations


class SemanticError(Exception):
    """语义目录、MQL 或编译失败；code 面向 API 与日志。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        details: dict[str, object] | None = None,
    ) -> None:
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class SemanticCatalogNotFound(SemanticError):
    """当前数据源没有可匹配的认证语义目录。"""

    def __init__(self) -> None:
        super().__init__("SEMANTIC_CATALOG_NOT_FOUND", "当前数据源尚未配置认证语义目录")


class SemanticValidationError(SemanticError):
    """MQL 与目录不一致。"""


class SemanticCompileError(SemanticError):
    """受限公式或 SQL 编译失败。"""
