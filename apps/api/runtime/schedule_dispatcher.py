"""定时任务调度器：按固定间隔扫描到期任务，失败不中断循环。"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from application.schedule_service import ScheduleService
from server.config import Settings
from sqlalchemy.ext.asyncio import async_sessionmaker

logger = logging.getLogger(__name__)


class ScheduleDispatcher:
    """单进程轻量调度器；生产为单 worker，多 worker 时由数据库到期时间保证幂等窗口。"""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker,
        settings: Settings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    def start(self) -> None:
        if not self._settings.scheduler_enabled or self._task is not None:
            return
        self._task = asyncio.create_task(self._loop(), name="chatbi-schedule-dispatcher")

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
        """执行一次到期检查；供测试与手工触发复用。"""

        moment = now or datetime.now(UTC)
        async with self._session_factory() as session:
            executed = 0
            try:
                jobs = await _due_jobs(session, moment)
                for job in jobs:
                    service = ScheduleService(
                        session,
                        self._settings,
                        enterprise_id=job.enterprise_id,
                    )
                    try:
                        await service.execute_job(job, now=moment)
                        executed += 1
                    except Exception:  # noqa: BLE001 - 单任务失败不能中断调度
                        logger.exception("Schedule job failed job_id=%s", job.id)
                await session.commit()
            except Exception:  # noqa: BLE001
                await session.rollback()
                logger.exception("Schedule tick failed")
            return executed

    async def _loop(self) -> None:
        while not self._stopping.is_set():
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - 调度循环必须自愈
                logger.exception("Schedule dispatcher tick crashed")
            try:
                await asyncio.wait_for(
                    self._stopping.wait(),
                    timeout=self._settings.scheduler_interval_seconds,
                )
            except TimeoutError:
                continue


async def _due_jobs(session, moment: datetime):
    from metadata.governance_repository import ScheduleRepository

    return await ScheduleRepository(session).due_jobs(moment)
