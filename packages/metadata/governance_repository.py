"""企业治理相关的仓储：访问策略、指标授权、MCP 服务与定时任务。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from contracts.ids import make_id
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from metadata.models import (
    DataAccessPolicyModel,
    McpServerModel,
    MetricGrantModel,
    ScheduledJobModel,
    ScheduleRunModel,
)


class AccessPolicyRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_policies(
        self, enterprise_id: str, *, datasource_id: str | None = None
    ) -> list[DataAccessPolicyModel]:
        stmt = select(DataAccessPolicyModel).where(
            DataAccessPolicyModel.enterprise_id == enterprise_id
        )
        if datasource_id is not None:
            stmt = stmt.where(
                or_(
                    DataAccessPolicyModel.datasource_id == datasource_id,
                    DataAccessPolicyModel.datasource_id.is_(None),
                )
            )
        stmt = stmt.order_by(
            DataAccessPolicyModel.role,
            DataAccessPolicyModel.table_name,
        )
        return list(await self.db.scalars(stmt))

    async def get(self, policy_id: str) -> DataAccessPolicyModel | None:
        return await self.db.get(DataAccessPolicyModel, policy_id)

    async def find(
        self,
        enterprise_id: str,
        datasource_id: str | None,
        role: str,
        table_name: str | None,
    ) -> DataAccessPolicyModel | None:
        stmt = select(DataAccessPolicyModel).where(
            DataAccessPolicyModel.enterprise_id == enterprise_id,
            DataAccessPolicyModel.role == role,
            DataAccessPolicyModel.datasource_id.is_(None)
            if datasource_id is None
            else DataAccessPolicyModel.datasource_id == datasource_id,
            DataAccessPolicyModel.table_name.is_(None)
            if table_name is None
            else DataAccessPolicyModel.table_name == table_name,
        )
        return await self.db.scalar(stmt)

    async def create(self, **values: Any) -> DataAccessPolicyModel:
        model = DataAccessPolicyModel(id=make_id("policy"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def update(self, model: DataAccessPolicyModel, **changes: Any) -> DataAccessPolicyModel:
        for key, value in changes.items():
            setattr(model, key, value)
        model.updated_at = datetime.now(UTC)
        await self.db.flush()
        return model

    async def delete(self, model: DataAccessPolicyModel) -> None:
        await self.db.delete(model)
        await self.db.flush()


class MetricGrantRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_grants(self, enterprise_id: str) -> list[MetricGrantModel]:
        stmt = (
            select(MetricGrantModel)
            .where(MetricGrantModel.enterprise_id == enterprise_id)
            .order_by(MetricGrantModel.role, MetricGrantModel.metric_name)
        )
        return list(await self.db.scalars(stmt))

    async def replace_scope(
        self,
        *,
        enterprise_id: str,
        datasource_id: str | None,
        role: str,
        allowed_metrics: list[str],
    ) -> None:
        scope = [
            MetricGrantModel.enterprise_id == enterprise_id,
            MetricGrantModel.role == role,
        ]
        scope.append(
            MetricGrantModel.datasource_id.is_(None)
            if datasource_id is None
            else MetricGrantModel.datasource_id == datasource_id
        )
        await self.db.execute(delete(MetricGrantModel).where(*scope))
        for metric_name in dict.fromkeys(allowed_metrics):
            self.db.add(
                MetricGrantModel(
                    id=make_id("grant"),
                    enterprise_id=enterprise_id,
                    datasource_id=datasource_id,
                    role=role,
                    metric_name=metric_name,
                    allowed=True,
                )
            )
        await self.db.flush()

    async def allowed_for(
        self,
        *,
        enterprise_id: str,
        datasource_id: str | None,
        role: str,
    ) -> frozenset[str] | None:
        """返回该角色允许的指标集合；没有任何授权记录时返回 None 表示不限制。"""

        stmt = select(MetricGrantModel.metric_name).where(
            MetricGrantModel.enterprise_id == enterprise_id,
            MetricGrantModel.role == role,
            MetricGrantModel.allowed.is_(True),
        )
        stmt = stmt.where(
            MetricGrantModel.datasource_id.is_(None)
            if datasource_id is None
            else or_(
                MetricGrantModel.datasource_id == datasource_id,
                MetricGrantModel.datasource_id.is_(None),
            )
        )
        names = {name for name in await self.db.scalars(stmt)}
        if not names:
            return None
        return frozenset(names)


class McpServerRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_servers(self, enterprise_id: str | None) -> list[McpServerModel]:
        stmt = select(McpServerModel)
        if enterprise_id is not None:
            stmt = stmt.where(
                or_(
                    McpServerModel.enterprise_id == enterprise_id,
                    McpServerModel.enterprise_id.is_(None),
                )
            )
        stmt = stmt.order_by(McpServerModel.name)
        return list(await self.db.scalars(stmt))

    async def get(self, server_id: str) -> McpServerModel | None:
        return await self.db.get(McpServerModel, server_id)

    async def create(self, **values: Any) -> McpServerModel:
        model = McpServerModel(id=make_id("mcp"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def update(self, model: McpServerModel, **changes: Any) -> McpServerModel:
        for key, value in changes.items():
            setattr(model, key, value)
        model.updated_at = datetime.now(UTC)
        await self.db.flush()
        return model

    async def delete(self, model: McpServerModel) -> None:
        await self.db.delete(model)
        await self.db.flush()


class ScheduleRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_jobs(self, enterprise_id: str) -> list[ScheduledJobModel]:
        stmt = (
            select(ScheduledJobModel)
            .where(ScheduledJobModel.enterprise_id == enterprise_id)
            .order_by(ScheduledJobModel.created_at)
        )
        return list(await self.db.scalars(stmt))

    async def get_job(self, job_id: str) -> ScheduledJobModel | None:
        return await self.db.get(ScheduledJobModel, job_id)

    async def create_job(self, **values: Any) -> ScheduledJobModel:
        model = ScheduledJobModel(id=make_id("job"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def update_job(self, model: ScheduledJobModel, **changes: Any) -> ScheduledJobModel:
        for key, value in changes.items():
            setattr(model, key, value)
        model.updated_at = datetime.now(UTC)
        await self.db.flush()
        return model

    async def delete_job(self, model: ScheduledJobModel) -> None:
        await self.db.delete(model)
        await self.db.flush()

    async def due_jobs(self, now: datetime, *, limit: int = 10) -> list[ScheduledJobModel]:
        stmt = (
            select(ScheduledJobModel)
            .where(
                ScheduledJobModel.enabled.is_(True),
                ScheduledJobModel.next_run_at.is_not(None),
                ScheduledJobModel.next_run_at <= now,
            )
            .order_by(ScheduledJobModel.next_run_at)
            .limit(limit)
        )
        return list(await self.db.scalars(stmt))

    async def create_run(self, **values: Any) -> ScheduleRunModel:
        model = ScheduleRunModel(id=make_id("schedrun"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def finish_run(self, model: ScheduleRunModel, **changes: Any) -> ScheduleRunModel:
        for key, value in changes.items():
            setattr(model, key, value)
        await self.db.flush()
        return model

    async def list_runs(self, job_id: str, *, limit: int = 20) -> list[ScheduleRunModel]:
        stmt = (
            select(ScheduleRunModel)
            .where(ScheduleRunModel.job_id == job_id)
            .order_by(ScheduleRunModel.started_at.desc())
            .limit(limit)
        )
        return list(await self.db.scalars(stmt))
