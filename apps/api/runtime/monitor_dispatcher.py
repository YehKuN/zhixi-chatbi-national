"""监控调度器：按 schedule_spec 到期检查预警监控项，并把变化推给站内记录与 Webhook。"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from application.dataset_overview import DatasetOverviewService, OverviewCache
from application.datasource_factory import build_datasource_service
from application.personal_service import PersonalService
from application.schedule_service import next_run_after
from application.secret_cipher import SecretCipher
from application.webhook_service import WebhookService
from metadata.models import MonitorModel
from metadata.personal_repository import MonitorRepository
from server.config import Settings
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

logger = logging.getLogger(__name__)


class MonitorDispatcher:
    """单进程轻量调度；单条监控失败不中断整轮，也不影响定时任务调度器。"""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker,
        settings: Settings,
        datalink_client,
        overview_cache: OverviewCache,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._datalink_client = datalink_client
        self._cache = overview_cache
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    def start(self) -> None:
        if not self._settings.scheduler_enabled or self._task is not None:
            return
        self._task = asyncio.create_task(self._loop(), name="chatbi-monitor-dispatcher")

    async def stop(self) -> None:
        self._stopping.set()
        task = self._task
        self._task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    async def tick(self, *, now: datetime | None = None) -> int:
        moment = now or datetime.now(UTC)
        async with self._session_factory() as session:
            executed = 0
            try:
                repo = MonitorRepository(session)
                due = [
                    monitor
                    for monitor in await repo.due(moment)
                    if _is_due(monitor, moment)
                ]
                if not due:
                    return 0
                datasources = build_datasource_service(
                    session,
                    self._settings,
                    datalink_client=self._datalink_client,
                )
                overviews = DatasetOverviewService(
                    datasources,
                    self._cache,
                    query_timeout_seconds=self._settings.query_timeout_seconds,
                )
                cipher = SecretCipher(self._settings.secret_master_key)
                for monitor in due:
                    previous_value = monitor.last_value
                    service = PersonalService(
                        session,
                        enterprise_id=monitor.enterprise_id,
                        user_id=monitor.user_id,
                        overviews=overviews,
                    )
                    try:
                        run = await service.check_monitor(monitor.id)
                        executed += 1
                    except Exception:  # noqa: BLE001 - 单条监控失败不阻断其它监控
                        logger.exception("Monitor check failed monitor_id=%s", monitor.id)
                        continue
                    if run.status in ("changed", "resolved"):
                        await _notify_webhooks(
                            session, self._settings, cipher, monitor, run, previous_value
                        )
                await session.commit()
            except Exception:  # noqa: BLE001
                await session.rollback()
                logger.exception("Monitor tick failed")
            return executed

    async def _loop(self) -> None:
        while not self._stopping.is_set():
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - 调度循环必须自愈
                logger.exception("Monitor dispatcher tick crashed")
            try:
                await asyncio.wait_for(
                    self._stopping.wait(),
                    timeout=self._settings.scheduler_interval_seconds,
                )
            except TimeoutError:
                continue


def _is_due(monitor: MonitorModel, moment: datetime) -> bool:
    base = monitor.last_checked_at or monitor.created_at
    try:
        next_due = next_run_after(monitor.schedule_spec, now=base)
    except Exception:  # noqa: BLE001 - 表达式异常时跳过，避免卡住整轮
        return False
    return next_due <= moment


async def _notify_webhooks(
    session,
    settings: Settings,
    cipher: SecretCipher,
    monitor: MonitorModel,
    run,
    previous_value: float | None,
) -> None:
    webhooks = WebhookService(
        session,
        enterprise_id=monitor.enterprise_id,
        cipher=cipher,
        allow_private_hosts=settings.app_env == "development",
    )
    await webhooks.notify(
        {
            "event": f"monitor.{run.status}",
            "monitor": {"id": monitor.id, "title": monitor.title},
            "datasource_id": monitor.datasource_id,
            "previous": previous_value,
            "current": run.value,
            "summary": run.summary,
            "checked_at": run.created_at.isoformat(),
        }
    )


async def due_monitors(session, moment: datetime) -> list[MonitorModel]:
    """供测试直接查询到期监控项。"""

    stmt = select(MonitorModel).where(MonitorModel.state == "active")
    return [row for row in await session.scalars(stmt) if _is_due(row, moment)]
