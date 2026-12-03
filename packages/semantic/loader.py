"""认证语义目录的加载、校验与数据源匹配。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from contracts.datasources import SchemaSummaryRead
from contracts.semantic import SemanticCatalog

from semantic.errors import SemanticCatalogNotFound, SemanticError


def load_catalog(path: Path) -> SemanticCatalog:
    """读取单个 YAML 目录；任何结构错误都带文件路径返回。"""

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise SemanticError(
            "SEMANTIC_CATALOG_INVALID",
            f"语义目录读取失败: {path.name}",
            details={"path": str(path), "error": str(exc)},
        ) from exc
    if not isinstance(raw, dict):
        raise SemanticError(
            "SEMANTIC_CATALOG_INVALID",
            f"语义目录必须是对象: {path.name}",
            details={"path": str(path)},
        )
    try:
        return SemanticCatalog.model_validate(raw)
    except Exception as exc:
        raise SemanticError(
            "SEMANTIC_CATALOG_INVALID",
            f"语义目录校验失败: {path.name}",
            details={"path": str(path), "error": str(exc)},
        ) from exc


def load_catalog_directory(root: Path) -> dict[str, SemanticCatalog]:
    """加载目录下全部 yaml/yml；空目录返回空字典。"""

    if not root.exists():
        return {}
    catalogs: dict[str, SemanticCatalog] = {}
    for path in sorted(root.glob("*.y*ml")):
        catalog = load_catalog(path)
        if catalog.id in catalogs:
            raise SemanticError(
                "SEMANTIC_CATALOG_DUPLICATE",
                f"语义目录 id 重复: {catalog.id}",
                details={"catalog_id": catalog.id},
            )
        catalogs[catalog.id] = catalog
    return catalogs


@lru_cache(maxsize=8)
def get_catalog_registry(root: str) -> SemanticCatalogRegistry:
    """进程内缓存目录；目录变更后需重启或显式清理缓存。"""

    return SemanticCatalogRegistry.from_directory(Path(root))


class SemanticCatalogRegistry:
    """按数据源 Schema 选择目录；匹配规则必须稳定、可解释。"""

    def __init__(self, catalogs: dict[str, SemanticCatalog]) -> None:
        self._catalogs = dict(catalogs)

    @classmethod
    def from_directory(cls, root: Path) -> SemanticCatalogRegistry:
        return cls(load_catalog_directory(root))

    def all(self) -> list[SemanticCatalog]:
        return sorted(
            self._catalogs.values(),
            key=lambda item: (-item.priority, -item.version, item.id),
        )

    def get(self, catalog_id: str) -> SemanticCatalog:
        catalog = self._catalogs.get(catalog_id)
        if catalog is None:
            raise SemanticCatalogNotFound()
        return catalog

    def match(self, schema: SchemaSummaryRead) -> SemanticCatalog:
        """选第一个 match_columns 全部存在的目录；优先级高者优先。"""

        columns_by_table = {
            table.name: {column.name for column in table.columns} for table in schema.tables
        }
        candidates: list[SemanticCatalog] = []
        for catalog in self._catalogs.values():
            if catalog.model.table not in columns_by_table:
                continue
            table_columns = columns_by_table[catalog.model.table]
            if all(column in table_columns for column in catalog.match_columns):
                candidates.append(catalog)
        if not candidates:
            raise SemanticCatalogNotFound()
        candidates.sort(key=lambda item: (-item.priority, -item.version, item.id))
        return candidates[0]
