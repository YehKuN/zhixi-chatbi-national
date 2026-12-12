"""指标级权限解析：按企业与角色给出语义指标白名单。"""

from __future__ import annotations

from metadata.governance_repository import MetricGrantRepository
from sqlalchemy.ext.asyncio import AsyncSession


class MetricPermissionResolver:
    """没有授权记录时返回 None，表示此前的“全部指标可用”行为不变。"""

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

    async def allowed_metrics(self, datasource_id: str) -> frozenset[str] | None:
        if self._enterprise_id is None or self._role is None:
            return None
        return await MetricGrantRepository(self._db).allowed_for(
            enterprise_id=self._enterprise_id,
            datasource_id=datasource_id,
            role=self._role,
        )
