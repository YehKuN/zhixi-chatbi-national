"""统一语义内核的应用服务：选目录、编译 MQL、只读执行与答案格式化。"""

from __future__ import annotations

from contracts.datasources import DataSourceRead
from contracts.errors import AppError, ErrorCode
from contracts.semantic import (
    CompiledSemanticQuery,
    ContextPack,
    DimensionExplanation,
    MetricExplanation,
    MQLQuery,
    SemanticCatalog,
    SemanticCatalogRead,
    SemanticParseResult,
    SemanticQueryRead,
)
from data_gateway.types import QueryCancelToken
from semantic.compiler import compile_semantic_query
from semantic.context import build_context_pack
from semantic.errors import SemanticCatalogNotFound, SemanticError
from semantic.formatter import format_semantic_answer
from semantic.loader import SemanticCatalogRegistry
from semantic.parser import parse_question

from application.datasources import DataSourceService
from application.metric_permissions import MetricPermissionResolver


class SemanticService:
    """语义目录与数据源绑定；查询始终复用只读网关和审计。"""

    def __init__(
        self,
        datasources: DataSourceService,
        registry: SemanticCatalogRegistry,
        *,
        query_timeout_seconds: int = 15,
        metric_grants: MetricPermissionResolver | None = None,
    ) -> None:
        self._datasources = datasources
        self._registry = registry
        self._query_timeout_seconds = query_timeout_seconds
        self._metric_grants = metric_grants

    async def _allowed_metrics(self, datasource_id: str) -> frozenset[str] | None:
        if self._metric_grants is None:
            return None
        return await self._metric_grants.allowed_metrics(datasource_id)

    def _scoped_catalog(
        self, catalog: SemanticCatalog, allowed: frozenset[str] | None
    ) -> SemanticCatalog:
        """按角色指标白名单裁剪目录；白名单为空表示不限制。"""

        if allowed is None:
            return catalog
        metrics = [item for item in catalog.metrics if item.id in allowed]
        if not metrics:
            return catalog.model_copy(update={"metrics": catalog.metrics[:1]})
        return catalog.model_copy(update={"metrics": metrics})

    def _ensure_metrics_allowed(
        self, metrics: list[str], allowed: frozenset[str] | None
    ) -> None:
        if allowed is None:
            return
        forbidden = [metric for metric in metrics if metric not in allowed]
        if forbidden:
            raise AppError(
                ErrorCode.METRIC_FORBIDDEN,
                "当前角色无权访问该指标",
                status_code=403,
                details={"metrics": forbidden},
            )

    async def catalog(self, datasource_id: str) -> SemanticCatalogRead:
        _, catalog, allowed = await self._resolve(datasource_id)
        scoped = self._scoped_catalog(catalog, allowed)
        return SemanticCatalogRead(
            catalog_id=scoped.id,
            name=scoped.name,
            version=scoped.version,
            model_table=scoped.model.table,
            time_dimension=scoped.model.time_dimension,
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
                for item in scoped.metrics
            ],
            dimensions=[
                DimensionExplanation(
                    id=item.id,
                    name=item.name,
                    type=item.type,
                    format=item.format,
                )
                for item in scoped.dimensions
            ],
        )

    async def context(
        self,
        datasource_id: str,
        question: str,
        *,
        max_tokens: int = 6_000,
    ) -> ContextPack:
        """构建 Context Pack；只读目录与 Schema，不执行查询。"""

        source, catalog, allowed = await self._resolve(datasource_id)
        parsed = parse_question(question, catalog)
        return build_context_pack(
            question,
            self._scoped_catalog(catalog, allowed),
            parsed=parsed,
            schema=source.schema_summary,
            max_tokens=max_tokens,
        )

    async def parse(self, datasource_id: str, question: str) -> SemanticParseResult:
        source, catalog, allowed = await self._resolve(datasource_id)
        if source.schema_summary is None:
            raise SemanticCatalogNotFound()
        result = parse_question(question, catalog)
        if result.query is None:
            return result
        self._ensure_metrics_allowed(list(result.query.metrics), allowed)
        try:
            compile_semantic_query(
                catalog,
                result.query,
                dialect=source.schema_summary.dialect,
                schema=source.schema_summary,
            )
        except SemanticError as exc:
            return SemanticParseResult(
                question=question,
                matched=False,
                confidence=0,
                reason=f"解析结果未通过编译校验: {exc.message}",
            )
        return result

    async def compile(self, datasource_id: str, mql: MQLQuery) -> CompiledSemanticQuery:
        source, catalog, allowed = await self._resolve(datasource_id)
        if source.schema_summary is None:
            raise SemanticCatalogNotFound()
        self._ensure_metrics_allowed(list(mql.metrics), allowed)
        return compile_semantic_query(
            catalog,
            mql,
            dialect=source.schema_summary.dialect,
            schema=source.schema_summary,
        )

    async def query(
        self,
        datasource_id: str,
        mql: MQLQuery,
        *,
        max_rows: int | None = None,
    ) -> SemanticQueryRead:
        source, catalog, allowed = await self._resolve(datasource_id)
        if source.schema_summary is None:
            raise SemanticCatalogNotFound()
        self._ensure_metrics_allowed(list(mql.metrics), allowed)
        if max_rows is not None:
            mql = mql.model_copy(update={"limit": min(mql.limit, max_rows)})
        compiled = compile_semantic_query(
            catalog,
            mql,
            dialect=source.schema_summary.dialect,
            schema=source.schema_summary,
        )
        result = await self._datasources.run_readonly_sql(
            datasource_id=datasource_id,
            sql=compiled.sql,
            cancel_token=QueryCancelToken(),
            timeout_seconds=self._query_timeout_seconds,
            expected_schema_revision=source.schema_revision,
        )
        return SemanticQueryRead(
            catalog_id=compiled.catalog_id,
            catalog_version=compiled.catalog_version,
            dialect=compiled.dialect,
            sql=compiled.sql,
            columns=result.columns,
            rows=result.rows,
            row_count=result.row_count,
            audit_log_id=result.audit_log_id,
            artifact_id=result.artifact_id,
            elapsed_ms=result.elapsed_ms,
            explanation=compiled.explanation,
        )

    async def answer(
        self,
        datasource_id: str,
        question: str,
    ) -> tuple[str, SemanticQueryRead] | None:
        """解析并执行一条自然语言问题；未命中时返回 None。"""

        parsed = await self.parse(datasource_id, question)
        if not parsed.matched or parsed.query is None:
            return None
        result = await self.query(datasource_id, parsed.query)
        return format_semantic_answer(result), result

    async def _resolve(
        self, datasource_id: str
    ) -> tuple[DataSourceRead, SemanticCatalog, frozenset[str] | None]:
        source = await self._datasources.get(datasource_id)
        if source.schema_summary is None:
            raise SemanticCatalogNotFound()
        catalog = self._registry.match(source.schema_summary)
        allowed = await self._allowed_metrics(datasource_id)
        return source, catalog, allowed
