"""个人关注、预警监控与企业 Webhook 的仓储。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from contracts.ids import make_id
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from metadata.models import (
    MonitorModel,
    MonitorRunModel,
    UserFavoriteModel,
    WebhookEndpointModel,
)


class FavoriteRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list(
        self, *, user_id: str, enterprise_id: str, target_type: str | None = None
    ) -> list[UserFavoriteModel]:
        stmt = select(UserFavoriteModel).where(
            UserFavoriteModel.user_id == user_id,
            UserFavoriteModel.enterprise_id == enterprise_id,
        )
        if target_type is not None:
            stmt = stmt.where(UserFavoriteModel.target_type == target_type)
        stmt = stmt.order_by(UserFavoriteModel.created_at.desc())
        return list(await self.db.scalars(stmt))

    async def find(
        self, *, user_id: str, target_type: str, target_key: str
    ) -> UserFavoriteModel | None:
        stmt = select(UserFavoriteModel).where(
            UserFavoriteModel.user_id == user_id,
            UserFavoriteModel.target_type == target_type,
            UserFavoriteModel.target_key == target_key,
        )
        return await self.db.scalar(stmt)

    async def get_for_user(self, favorite_id: str, *, user_id: str) -> UserFavoriteModel | None:
        stmt = select(UserFavoriteModel).where(
            UserFavoriteModel.id == favorite_id,
            UserFavoriteModel.user_id == user_id,
        )
        return await self.db.scalar(stmt)

    async def create(self, **values: Any) -> UserFavoriteModel:
        existing = await self.find(
            user_id=values["user_id"],
            target_type=values["target_type"],
            target_key=values["target_key"],
        )
        if existing is not None:
            # 重复关注保持幂等：只刷新展示字段，不产生第二条记录。
            existing.title = values["title"]
            existing.subtitle = values.get("subtitle")
            existing.meta_json = values.get("meta_json")
            await self.db.flush()
            return existing
        model = UserFavoriteModel(id=make_id("fav"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def delete(self, model: UserFavoriteModel) -> None:
        await self.db.delete(model)
        await self.db.flush()

    async def counts(self, *, user_id: str, enterprise_id: str) -> dict[str, int]:
        stmt = (
            select(UserFavoriteModel.target_type, func.count())
            .where(
                UserFavoriteModel.user_id == user_id,
                UserFavoriteModel.enterprise_id == enterprise_id,
            )
            .group_by(UserFavoriteModel.target_type)
        )
        return {row[0]: int(row[1]) for row in await self.db.execute(stmt)}


class MonitorRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list(self, *, user_id: str, enterprise_id: str) -> list[MonitorModel]:
        stmt = (
            select(MonitorModel)
            .where(
                MonitorModel.user_id == user_id,
                MonitorModel.enterprise_id == enterprise_id,
            )
            .order_by(MonitorModel.created_at.desc())
        )
        return list(await self.db.scalars(stmt))

    async def get_for_user(self, monitor_id: str, *, user_id: str) -> MonitorModel | None:
        stmt = select(MonitorModel).where(
            MonitorModel.id == monitor_id,
            MonitorModel.user_id == user_id,
        )
        return await self.db.scalar(stmt)

    async def find(
        self,
        *,
        user_id: str,
        datasource_id: str,
        alert_code: str,
        alert_subject: str,
    ) -> MonitorModel | None:
        stmt = select(MonitorModel).where(
            MonitorModel.user_id == user_id,
            MonitorModel.datasource_id == datasource_id,
            MonitorModel.alert_code == alert_code,
            MonitorModel.alert_subject == alert_subject,
        )
        return await self.db.scalar(stmt)

    async def create(self, **values: Any) -> MonitorModel:
        model = MonitorModel(id=make_id("mon"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def delete(self, model: MonitorModel) -> None:
        await self.db.delete(model)
        await self.db.flush()

    async def due(self, moment: datetime) -> list[MonitorModel]:
        """到期判断交给服务层按 schedule_spec 计算，这里只取活跃项。"""

        stmt = select(MonitorModel).where(MonitorModel.state == "active")
        return list(await self.db.scalars(stmt))

    async def list_runs(self, monitor_id: str, *, limit: int = 20) -> list[MonitorRunModel]:
        stmt = (
            select(MonitorRunModel)
            .where(MonitorRunModel.monitor_id == monitor_id)
            .order_by(MonitorRunModel.created_at.desc())
            .limit(limit)
        )
        return list(await self.db.scalars(stmt))

    async def add_run(self, **values: Any) -> MonitorRunModel:
        model = MonitorRunModel(id=make_id("monitorrun"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def last_change_at(self, *, user_id: str, enterprise_id: str) -> datetime | None:
        stmt = (
            select(func.max(MonitorRunModel.created_at))
            .join(MonitorModel, MonitorModel.id == MonitorRunModel.monitor_id)
            .where(
                MonitorModel.user_id == user_id,
                MonitorModel.enterprise_id == enterprise_id,
                MonitorRunModel.status.in_(("changed", "resolved")),
            )
        )
        return await self.db.scalar(stmt)

    async def status_counts(self, *, user_id: str, enterprise_id: str) -> tuple[int, int]:
        active_stmt = select(func.count()).where(
            MonitorModel.user_id == user_id,
            MonitorModel.enterprise_id == enterprise_id,
            MonitorModel.state == "active",
        )
        changed_stmt = select(func.count()).where(
            MonitorModel.user_id == user_id,
            MonitorModel.enterprise_id == enterprise_id,
            MonitorModel.last_status == "changed",
        )
        active = int((await self.db.scalar(active_stmt)) or 0)
        changed = int((await self.db.scalar(changed_stmt)) or 0)
        return active, changed

    async def clear_user(self, *, user_id: str, enterprise_id: str) -> None:
        await self.db.execute(
            delete(MonitorRunModel).where(
                MonitorRunModel.monitor_id.in_(
                    select(MonitorModel.id).where(
                        MonitorModel.user_id == user_id,
                        MonitorModel.enterprise_id == enterprise_id,
                    )
                )
            )
        )
        await self.db.execute(
            delete(MonitorModel).where(
                MonitorModel.user_id == user_id,
                MonitorModel.enterprise_id == enterprise_id,
            )
        )
        await self.db.flush()


class WebhookRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list(self, enterprise_id: str) -> list[WebhookEndpointModel]:
        stmt = (
            select(WebhookEndpointModel)
            .where(WebhookEndpointModel.enterprise_id == enterprise_id)
            .order_by(WebhookEndpointModel.created_at.desc())
        )
        return list(await self.db.scalars(stmt))

    async def enabled(self, enterprise_id: str) -> list[WebhookEndpointModel]:
        stmt = select(WebhookEndpointModel).where(
            WebhookEndpointModel.enterprise_id == enterprise_id,
            WebhookEndpointModel.enabled.is_(True),
        )
        return list(await self.db.scalars(stmt))

    async def get(self, webhook_id: str, enterprise_id: str) -> WebhookEndpointModel | None:
        stmt = select(WebhookEndpointModel).where(
            WebhookEndpointModel.id == webhook_id,
            WebhookEndpointModel.enterprise_id == enterprise_id,
        )
        return await self.db.scalar(stmt)

    async def create(self, **values: Any) -> WebhookEndpointModel:
        model = WebhookEndpointModel(id=make_id("hook"), **values)
        self.db.add(model)
        await self.db.flush()
        return model

    async def delete(self, model: WebhookEndpointModel) -> None:
        await self.db.delete(model)
        await self.db.flush()
