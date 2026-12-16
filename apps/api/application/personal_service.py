"""个人关注与预警监控：收藏、监控项、立即检查与检查历史。"""

from __future__ import annotations

from datetime import UTC, datetime

from contracts.errors import AppError, ErrorCode
from contracts.personal import (
    FavoriteCounts,
    FavoriteCreate,
    FavoriteListRead,
    FavoriteRead,
    MeSummaryRead,
    MonitorCreate,
    MonitorListRead,
    MonitorRead,
    MonitorRunListRead,
    MonitorRunRead,
    MonitorUpdate,
)
from metadata.models import DataSourceModel, MonitorModel
from metadata.personal_repository import FavoriteRepository, MonitorRepository
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from application.dataset_overview import DatasetOverviewService
from application.schedule_service import validate_schedule_spec


class PersonalService:
    """所有查询都按 enterprise_id + user_id 双重过滤，跨企业一律视为不存在。"""

    def __init__(
        self,
        db: AsyncSession,
        *,
        enterprise_id: str,
        user_id: str,
        overviews: DatasetOverviewService,
    ) -> None:
        self._db = db
        self._enterprise_id = enterprise_id
        self._user_id = user_id
        self._overviews = overviews
        self._favorites = FavoriteRepository(db)
        self._monitors = MonitorRepository(db)

    # ---------- 关注 ----------

    async def list_favorites(self, target_type: str | None = None) -> FavoriteListRead:
        rows = await self._favorites.list(
            user_id=self._user_id,
            enterprise_id=self._enterprise_id,
            target_type=target_type,
        )
        items = [
            FavoriteRead(
                id=row.id,
                target_type=row.target_type,  # type: ignore[arg-type]
                target_key=row.target_key,
                title=row.title,
                subtitle=row.subtitle,
                meta=row.meta_json,
                created_at=row.created_at,
            )
            for row in rows
        ]
        return FavoriteListRead(items=items, total=len(items))

    async def add_favorite(self, payload: FavoriteCreate) -> FavoriteRead:
        row = await self._favorites.create(
            enterprise_id=self._enterprise_id,
            user_id=self._user_id,
            target_type=payload.target_type,
            target_key=payload.target_key,
            title=payload.title,
            subtitle=payload.subtitle,
            meta_json=payload.meta,
        )
        return FavoriteRead(
            id=row.id,
            target_type=row.target_type,  # type: ignore[arg-type]
            target_key=row.target_key,
            title=row.title,
            subtitle=row.subtitle,
            meta=row.meta_json,
            created_at=row.created_at,
        )

    async def delete_favorite(self, favorite_id: str) -> bool:
        row = await self._favorites.get_for_user(favorite_id, user_id=self._user_id)
        if row is None:
            return False
        await self._favorites.delete(row)
        return True

    # ---------- 监控 ----------

    async def list_monitors(self) -> MonitorListRead:
        rows = await self._monitors.list(
            user_id=self._user_id, enterprise_id=self._enterprise_id
        )
        names = await self._datasource_names({row.datasource_id for row in rows})
        items = [self._monitor_read(row, names.get(row.datasource_id)) for row in rows]
        return MonitorListRead(items=items, total=len(items))

    async def create_monitor(self, payload: MonitorCreate) -> MonitorRead:
        datasource = await self._datasource(payload.datasource_id)
        subject = payload.alert_subject.strip()
        existing = await self._monitors.find(
            user_id=self._user_id,
            datasource_id=payload.datasource_id,
            alert_code=payload.alert_code,
            alert_subject=subject,
        )
        if existing is not None:
            raise AppError(
                ErrorCode.MONITOR_DUPLICATED,
                "该预警已经在监控列表中",
                status_code=409,
            )
        row = await self._monitors.create(
            enterprise_id=self._enterprise_id,
            user_id=self._user_id,
            datasource_id=payload.datasource_id,
            alert_code=payload.alert_code,
            alert_subject=subject,
            title=payload.title,
            threshold_pct=payload.threshold_pct,
            schedule_spec=validate_schedule_spec(payload.schedule_spec),
            state="active",
        )
        return self._monitor_read(row, datasource.name)

    async def update_monitor(self, monitor_id: str, payload: MonitorUpdate) -> MonitorRead:
        row = await self._require_monitor(monitor_id)
        if payload.state is not None:
            row.state = payload.state
        if payload.threshold_pct is not None:
            row.threshold_pct = payload.threshold_pct
        if payload.schedule_spec is not None:
            row.schedule_spec = validate_schedule_spec(payload.schedule_spec)
        await self._db.flush()
        names = await self._datasource_names({row.datasource_id})
        return self._monitor_read(row, names.get(row.datasource_id))

    async def delete_monitor(self, monitor_id: str) -> bool:
        row = await self._monitors.get_for_user(monitor_id, user_id=self._user_id)
        if row is None:
            return False
        await self._monitors.delete(row)
        return True

    async def list_runs(self, monitor_id: str, *, limit: int = 20) -> MonitorRunListRead:
        await self._require_monitor(monitor_id)
        rows = await self._monitors.list_runs(monitor_id, limit=limit)
        items = [
            MonitorRunRead(
                id=row.id,
                monitor_id=row.monitor_id,
                status=row.status,  # type: ignore[arg-type]
                summary=row.summary,
                value=row.value,
                created_at=row.created_at,
            )
            for row in rows
        ]
        return MonitorRunListRead(items=items, total=len(items))

    async def check_monitor(self, monitor_id: str) -> MonitorRunRead:
        row = await self._require_monitor(monitor_id)
        return await self._run_check(row)

    # ---------- 汇总 ----------

    async def summary(self) -> MeSummaryRead:
        counts = await self._favorites.counts(
            user_id=self._user_id, enterprise_id=self._enterprise_id
        )
        active, changed = await self._monitors.status_counts(
            user_id=self._user_id, enterprise_id=self._enterprise_id
        )
        last_change = await self._monitors.last_change_at(
            user_id=self._user_id, enterprise_id=self._enterprise_id
        )
        return MeSummaryRead(
            favorites=FavoriteCounts(
                alert=counts.get("alert", 0),
                report=counts.get("report", 0),
                session=counts.get("session", 0),
            ),
            monitors_active=active,
            monitors_changed=changed,
            last_change_at=last_change,
        )

    # ---------- 检查执行 ----------

    async def _run_check(self, monitor: MonitorModel) -> MonitorRunRead:
        status, summary, value = await self._evaluate(monitor)
        monitor.last_status = status
        monitor.last_value = value if value is not None else monitor.last_value
        monitor.last_detail = summary
        monitor.last_checked_at = datetime.now(UTC)
        run = await self._monitors.add_run(
            monitor_id=monitor.id,
            status=status,
            summary=summary,
            value=value,
        )
        return MonitorRunRead(
            id=run.id,
            monitor_id=run.monitor_id,
            status=run.status,  # type: ignore[arg-type]
            summary=run.summary,
            value=run.value,
            created_at=run.created_at,
        )

    async def _evaluate(self, monitor: MonitorModel) -> tuple[str, str, float | None]:
        try:
            overview = await self._overviews.get(monitor.datasource_id, refresh=True)
        except AppError as error:
            return "failed", f"数据源不可用：{error.message}", None
        except Exception as error:  # noqa: BLE001 - 单次检查失败要落库而不是抛出
            return "failed", f"检查失败：{error}", None

        subject = monitor.alert_subject or ""
        matched = next(
            (
                alert
                for alert in overview.alerts
                if (alert.code or "") == monitor.alert_code
                and (alert.subject or "") == subject
            ),
            None,
        )
        if matched is None:
            return "resolved", "本次刷新未再触发同一预警，视为已解除。", None

        current = matched.value
        if current is None:
            return "ok", "该预警没有可比较的数值，仅记录存在状态。", None
        if monitor.last_value is None:
            return "ok", f"首次检查：当前值 {current:.2f}。", current
        delta = abs(current - monitor.last_value)
        if delta >= monitor.threshold_pct:
            return (
                "changed",
                f"变化 {delta:.2f}，超过阈值 {monitor.threshold_pct:.0f}："
                f"{monitor.last_value:.2f} → {current:.2f}。",
                current,
            )
        return "ok", f"变化 {delta:.2f}，未超过阈值 {monitor.threshold_pct:.0f}。", current

    async def _require_monitor(self, monitor_id: str) -> MonitorModel:
        row = await self._monitors.get_for_user(monitor_id, user_id=self._user_id)
        if row is None:
            raise AppError(ErrorCode.MONITOR_NOT_FOUND, "监控项不存在", status_code=404)
        return row

    async def _datasource(self, datasource_id: str) -> DataSourceModel:
        stmt = select(DataSourceModel).where(
            DataSourceModel.id == datasource_id,
            DataSourceModel.enterprise_id == self._enterprise_id,
        )
        row = await self._db.scalar(stmt)
        if row is None:
            raise AppError(ErrorCode.DATASOURCE_NOT_FOUND, "数据源不存在", status_code=404)
        return row

    async def _datasource_names(self, ids: set[str]) -> dict[str, str]:
        if not ids:
            return {}
        stmt = select(DataSourceModel.id, DataSourceModel.name).where(
            DataSourceModel.id.in_(ids)
        )
        return {row[0]: row[1] for row in await self._db.execute(stmt)}

    @staticmethod
    def _monitor_read(row: MonitorModel, datasource_name: str | None) -> MonitorRead:
        return MonitorRead(
            id=row.id,
            datasource_id=row.datasource_id,
            datasource_name=datasource_name,
            alert_code=row.alert_code,
            alert_subject=row.alert_subject or None,
            title=row.title,
            threshold_pct=row.threshold_pct,
            schedule_spec=row.schedule_spec,
            state=row.state,  # type: ignore[arg-type]
            last_status=row.last_status,  # type: ignore[arg-type]
            last_value=row.last_value,
            last_detail=row.last_detail,
            last_checked_at=row.last_checked_at,
            created_at=row.created_at,
        )
