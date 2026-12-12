"""企业数据访问策略解析：把角色策略换算成网关可执行的遮蔽列与行级过滤。"""

from __future__ import annotations

from types import MappingProxyType

from contracts.datasources import SchemaSummaryRead
from data_gateway.types import AccessResolverPort, EffectiveAccess
from metadata.governance_repository import AccessPolicyRepository
from metadata.models import DataSourceModel
from sqlalchemy.ext.asyncio import AsyncSession


class AccessPolicyResolver(AccessResolverPort):
    """按企业 + 角色解析访问策略；无企业或角色时保持原有行为。"""

    def __init__(
        self,
        db: AsyncSession,
        *,
        enterprise_id: str | None,
        role: str | None,
    ) -> None:
        self._db = db
        self._enterprise_id = enterprise_id
        self._role = role

    async def effective(self, source: DataSourceModel) -> EffectiveAccess:
        explicit = frozenset(source.mask_fields_json or [])
        if self._enterprise_id is None or self._role is None:
            return EffectiveAccess(mask_fields=explicit)
        policies = await AccessPolicyRepository(self._db).list_policies(
            self._enterprise_id, datasource_id=source.id
        )
        masks = set(explicit)
        table_names = self._table_names(source)
        filters: dict[str, str] = {}
        for policy in policies:
            if not policy.enabled or policy.role != self._role:
                continue
            masks.update(policy.mask_columns_json or [])
            expression = (policy.row_filter or "").strip()
            if not expression:
                continue
            targets = [policy.table_name] if policy.table_name else table_names
            for table in targets:
                if not table:
                    continue
                previous = filters.get(table)
                filters[table] = (
                    f"({previous}) AND ({expression})" if previous else expression
                )
        return EffectiveAccess(
            mask_fields=frozenset(masks),
            row_filters=MappingProxyType(dict(filters)),
        )

    @staticmethod
    def _table_names(source: DataSourceModel) -> list[str]:
        if not source.schema_cache_json:
            return []
        try:
            schema = SchemaSummaryRead.model_validate(source.schema_cache_json)
        except ValueError:
            return []
        return [table.name for table in schema.tables]
