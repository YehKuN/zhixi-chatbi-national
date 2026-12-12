"""企业治理应用服务：数据访问策略与指标授权的校验和持久化。"""

from __future__ import annotations

from collections.abc import Iterable

from contracts.datasources import SchemaSummaryRead
from contracts.errors import AppError, ErrorCode
from contracts.policies import (
    AccessPolicyCreate,
    AccessPolicyListRead,
    AccessPolicyRead,
    AccessPolicyUpdate,
    MetricGrantListRead,
    MetricGrantRead,
    MetricGrantUpdate,
)
from data_gateway.row_policy import (
    RowPolicyError,
    normalize_where_expression,
    validate_filter_columns,
)
from metadata.governance_repository import AccessPolicyRepository, MetricGrantRepository
from metadata.models import DataAccessPolicyModel, DataSourceModel
from metadata.repositories import DataSourceRepository
from sqlalchemy.ext.asyncio import AsyncSession


class AccessPolicyService:
    """行级过滤与列级遮蔽策略；所有校验都以数据源真实 Schema 为准。"""

    def __init__(self, db: AsyncSession, enterprise_id: str | None) -> None:
        self._db = db
        self._enterprise_id = enterprise_id
        self._policies = AccessPolicyRepository(db)
        self._datasources = DataSourceRepository(db)

    def _scope(self) -> str:
        if self._enterprise_id is None:
            raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
        return self._enterprise_id

    async def list(self) -> AccessPolicyListRead:
        models = await self._policies.list_policies(self._scope())
        items = [_policy_read(model) for model in models]
        return AccessPolicyListRead(items=items, total=len(items))

    async def create(self, payload: AccessPolicyCreate) -> AccessPolicyRead:
        enterprise_id = self._scope()
        await self._validate_payload(
            datasource_id=payload.datasource_id,
            table_name=payload.table_name,
            row_filter=payload.row_filter,
            mask_columns=payload.mask_columns,
        )
        existing = await self._policies.find(
            enterprise_id,
            payload.datasource_id,
            payload.role,
            payload.table_name,
        )
        values = {
            "row_filter": (payload.row_filter or "").strip() or None,
            "mask_columns_json": sorted(set(payload.mask_columns)),
            "enabled": payload.enabled,
        }
        if existing is not None:
            model = await self._policies.update(existing, **values)
            return _policy_read(model)
        model = await self._policies.create(
            enterprise_id=enterprise_id,
            datasource_id=payload.datasource_id,
            role=payload.role,
            table_name=payload.table_name,
            **values,
        )
        return _policy_read(model)

    async def update(self, policy_id: str, payload: AccessPolicyUpdate) -> AccessPolicyRead:
        model = await self._get(policy_id)
        changes: dict[str, object] = {}
        if payload.table_name is not None:
            changes["table_name"] = payload.table_name
        if payload.row_filter is not None:
            changes["row_filter"] = payload.row_filter.strip() or None
        if payload.mask_columns is not None:
            changes["mask_columns_json"] = sorted(set(payload.mask_columns))
        if payload.enabled is not None:
            changes["enabled"] = payload.enabled
        await self._validate_payload(
            datasource_id=model.datasource_id,
            table_name=changes.get("table_name", model.table_name),
            row_filter=changes.get("row_filter", model.row_filter),
            mask_columns=changes.get("mask_columns_json", model.mask_columns_json) or [],
        )
        updated = await self._policies.update(model, **changes)
        return _policy_read(updated)

    async def delete(self, policy_id: str) -> bool:
        model = await self._get(policy_id)
        await self._policies.delete(model)
        return True

    async def _get(self, policy_id: str) -> DataAccessPolicyModel:
        model = await self._policies.get(policy_id)
        if model is None or model.enterprise_id != self._scope():
            raise AppError(ErrorCode.POLICY_NOT_FOUND, "访问策略不存在", status_code=404)
        return model

    async def _validate_payload(
        self,
        *,
        datasource_id: str | None,
        table_name: str | None,
        row_filter: str | None,
        mask_columns: Iterable[str],
    ) -> None:
        expression = (row_filter or "").strip()
        mask_list = list(mask_columns)
        if not expression and not mask_list:
            raise AppError(
                ErrorCode.POLICY_INVALID,
                "访问策略至少需要行级过滤或列级遮蔽中的一项",
                status_code=422,
            )
        if datasource_id is None:
            if expression and table_name is None:
                raise AppError(
                    ErrorCode.POLICY_INVALID,
                    "未绑定数据源时，行级过滤必须指定表名",
                    status_code=422,
                )
            if mask_list:
                raise AppError(
                    ErrorCode.POLICY_INVALID,
                    "未绑定数据源时不能配置列级遮蔽",
                    status_code=422,
                )
            return
        source = await self._datasources.get(datasource_id)
        if (
            source is None
            or source.enterprise_id != self._scope()
            or source.status == "deleted"
        ):
            raise AppError(ErrorCode.DATASOURCE_NOT_FOUND, "数据源不存在", status_code=404)
        schema = _schema_of(source)
        if schema is None:
            raise AppError(ErrorCode.DATASOURCE_NOT_READY, "数据源尚未完成检查", status_code=409)
        tables = {table.name.casefold(): table for table in schema.tables}
        if table_name is not None and table_name.casefold() not in tables:
            raise AppError(
                ErrorCode.POLICY_INVALID, "策略表名不在数据源 Schema 中", status_code=422
            )
        known_columns = {
            column.name.casefold()
            for table in schema.tables
            for column in table.columns
        }
        unknown_masks = [column for column in mask_list if column.casefold() not in known_columns]
        if unknown_masks:
            raise AppError(
                ErrorCode.POLICY_INVALID,
                "遮蔽列不在数据源 Schema 中",
                status_code=422,
                details={"columns": unknown_masks},
            )
        if not expression:
            return
        try:
            normalized = normalize_where_expression(expression, schema.dialect)
            target = (
                tables[table_name.casefold()]
                if table_name is not None
                else (schema.tables[0] if len(schema.tables) == 1 else None)
            )
            if target is not None:
                validate_filter_columns(
                    normalized,
                    dialect=schema.dialect,
                    columns=[column.name for column in target.columns],
                    table_name=target.name,
                )
        except RowPolicyError as exc:
            raise AppError(ErrorCode.POLICY_INVALID, exc.message, status_code=422) from None


class MetricGrantService:
    """指标白名单：没有记录表示不限制，写入空列表表示清除限制。"""

    def __init__(self, db: AsyncSession, enterprise_id: str | None) -> None:
        self._db = db
        self._enterprise_id = enterprise_id

    def _scope(self) -> str:
        if self._enterprise_id is None:
            raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
        return self._enterprise_id

    async def list(self) -> MetricGrantListRead:
        models = await MetricGrantRepository(self._db).list_grants(self._scope())
        grouped: dict[tuple[str, str | None], list[str]] = {}
        for model in models:
            grouped.setdefault((model.role, model.datasource_id), []).append(model.metric_name)
        items = [
            MetricGrantRead(
                role=role,  # type: ignore[arg-type]
                datasource_id=datasource_id,
                allowed_metrics=metrics,
            )
            for (role, datasource_id), metrics in grouped.items()
        ]
        return MetricGrantListRead(items=items, total=len(items))

    async def replace(self, payload: MetricGrantUpdate) -> MetricGrantRead:
        await MetricGrantRepository(self._db).replace_scope(
            enterprise_id=self._scope(),
            datasource_id=payload.datasource_id,
            role=payload.role,
            allowed_metrics=list(dict.fromkeys(payload.allowed_metrics)),
        )
        return MetricGrantRead(
            role=payload.role,
            datasource_id=payload.datasource_id,
            allowed_metrics=list(dict.fromkeys(payload.allowed_metrics)),
        )


def _schema_of(source: DataSourceModel) -> SchemaSummaryRead | None:
    if not source.schema_cache_json:
        return None
    try:
        return SchemaSummaryRead.model_validate(source.schema_cache_json)
    except ValueError:
        return None


def _policy_read(model: DataAccessPolicyModel) -> AccessPolicyRead:
    return AccessPolicyRead(
        id=model.id,
        datasource_id=model.datasource_id,
        role=model.role,  # type: ignore[arg-type]
        table_name=model.table_name,
        row_filter=model.row_filter,
        mask_columns=list(model.mask_columns_json or []),
        enabled=model.enabled,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )
