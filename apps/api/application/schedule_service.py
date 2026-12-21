"""定时任务：异常扫描与自动周报的解析、执行与运行记录。"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from contracts.anomalies import AnomalyScanRequest
from contracts.errors import AppError, ErrorCode
from contracts.scheduling import (
    ScheduledJobCreate,
    ScheduledJobListRead,
    ScheduledJobRead,
    ScheduledJobUpdate,
    ScheduleRunListRead,
    ScheduleRunRead,
)
from metadata.governance_repository import ScheduleRepository
from metadata.models import RunModel, ScheduledJobModel, SessionModel
from metadata.repositories import DataSourceRepository
from server.config import Settings
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from application.anomaly_service import AnomalyService
from application.datasource_factory import build_datasource_service
from application.secret_cipher import SecretCipher
from application.webhook_service import WebhookService

logger = logging.getLogger(__name__)
_LOCAL_ZONE = ZoneInfo("Asia/Shanghai")
_EVERY = re.compile(r"^every:(\d{1,5})$")
_DAILY = re.compile(r"^daily:([01]\d|2[0-3]):([0-5]\d)$")
_WEEKLY = re.compile(r"^weekly:([1-7]):([01]\d|2[0-3]):([0-5]\d)$")


def validate_schedule_spec(spec: str) -> str:
    """只接受 every / daily / weekly 三种可预测写法，拒绝任意 cron 表达式。"""

    cleaned = spec.strip()
    every = _EVERY.match(cleaned)
    if every is not None:
        minutes = int(every.group(1))
        if 5 <= minutes <= 10_080:
            return f"every:{minutes}"
    if _DAILY.match(cleaned) or _WEEKLY.match(cleaned):
        return cleaned
    raise AppError(
        ErrorCode.SCHEDULE_SPEC_INVALID,
        "定时表达式需为 every:<分钟>、daily:<HH:MM> 或 weekly:<1-7>:<HH:MM>",
        status_code=422,
    )


def next_run_after(spec: str, *, now: datetime | None = None) -> datetime:
    """按 Asia/Shanghai 计算下一次执行时间，并统一存 UTC。"""

    base = (now or datetime.now(UTC)).astimezone(_LOCAL_ZONE)
    every = _EVERY.match(spec)
    if every is not None:
        return (base + timedelta(minutes=int(every.group(1)))).astimezone(UTC)
    daily = _DAILY.match(spec)
    if daily is not None:
        hour, minute = int(daily.group(1)), int(daily.group(2))
        candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= base:
            candidate += timedelta(days=1)
        return candidate.astimezone(UTC)
    weekly = _WEEKLY.match(spec)
    if weekly is not None:
        weekday, hour, minute = (
            int(weekly.group(1)),
            int(weekly.group(2)),
            int(weekly.group(3)),
        )
        candidate = base.replace(hour=hour, minute=minute, second=0, microsecond=0)
        days_ahead = (weekday - candidate.isoweekday()) % 7
        candidate += timedelta(days=days_ahead)
        if candidate <= base:
            candidate += timedelta(days=7)
        return candidate.astimezone(UTC)
    raise AppError(
        ErrorCode.SCHEDULE_SPEC_INVALID,
        "定时表达式无法解析",
        status_code=422,
    )


class ScheduleService:
    """企业定时任务与运行历史；执行复用既有的确定性异常扫描。"""

    def __init__(
        self,
        db: AsyncSession,
        settings: Settings,
        *,
        enterprise_id: str | None,
        created_by_user_id: str | None = None,
    ) -> None:
        self._db = db
        self._settings = settings
        self._enterprise_id = enterprise_id
        self._created_by_user_id = created_by_user_id
        self._repo = ScheduleRepository(db)

    def _scope(self) -> str:
        if self._enterprise_id is None:
            raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
        return self._enterprise_id

    async def list_jobs(self) -> ScheduledJobListRead:
        models = await self._repo.list_jobs(self._scope())
        items = [_job_read(model) for model in models]
        return ScheduledJobListRead(items=items, total=len(items))

    async def create_job(self, payload: ScheduledJobCreate) -> ScheduledJobRead:
        spec = validate_schedule_spec(payload.schedule_spec)
        await self._validate_datasource(payload.datasource_id)
        model = await self._repo.create_job(
            enterprise_id=self._scope(),
            datasource_id=payload.datasource_id,
            kind=payload.kind,
            schedule_spec=spec,
            config_json=payload.config or None,
            enabled=payload.enabled,
            next_run_at=next_run_after(spec) if payload.enabled else None,
            created_by_user_id=self._created_by_user_id,
        )
        return _job_read(model)

    async def update_job(self, job_id: str, payload: ScheduledJobUpdate) -> ScheduledJobRead:
        model = await self._get_job(job_id)
        changes: dict[str, object] = {}
        if payload.datasource_id is not None:
            await self._validate_datasource(payload.datasource_id)
            changes["datasource_id"] = payload.datasource_id
        if payload.config is not None:
            changes["config_json"] = payload.config or None
        spec = model.schedule_spec
        if payload.schedule_spec is not None:
            spec = validate_schedule_spec(payload.schedule_spec)
            changes["schedule_spec"] = spec
        enabled = model.enabled if payload.enabled is None else payload.enabled
        if payload.enabled is not None:
            changes["enabled"] = enabled
        changes["next_run_at"] = next_run_after(spec) if enabled else None
        updated = await self._repo.update_job(model, **changes)
        return _job_read(updated)

    async def delete_job(self, job_id: str) -> bool:
        model = await self._get_job(job_id)
        await self._repo.delete_job(model)
        return True

    async def list_runs(self, job_id: str, *, limit: int = 20) -> ScheduleRunListRead:
        await self._get_job(job_id)
        models = await self._repo.list_runs(job_id, limit=limit)
        items = [_run_read(model) for model in models]
        return ScheduleRunListRead(items=items, total=len(items))

    async def run_now(self, job_id: str) -> ScheduleRunRead:
        model = await self._get_job(job_id)
        return await self.execute_job(model)

    async def execute_due(self, *, now: datetime | None = None) -> int:
        """执行所有到期的启用任务；单个任务失败不影响其它任务。"""

        moment = now or datetime.now(UTC)
        jobs = await self._repo.due_jobs(moment)
        for job in jobs:
            try:
                await self.execute_job(job, now=moment)
            except Exception:  # noqa: BLE001 - 单个任务失败不能中断调度循环
                continue
        return len(jobs)

    async def execute_job(
        self, job: ScheduledJobModel, *, now: datetime | None = None
    ) -> ScheduleRunRead:
        started = now or datetime.now(UTC)
        run = await self._repo.create_run(
            job_id=job.id,
            status="running",
            started_at=started,
        )
        summary: dict[str, object] | None = None
        markdown: str | None = None
        status = "succeeded"
        error_code: str | None = None
        error_message: str | None = None
        try:
            if job.kind == "anomaly_scan":
                summary, markdown = await self._run_anomaly_scan(job)
            else:
                summary, markdown = await self._run_weekly_report(job)
        except AppError as exc:
            status, error_code, error_message = "failed", str(exc.code), exc.message
            markdown = f"# 任务执行失败\n\n- 任务：{job.kind}\n- 原因：{exc.message}\n"
        except Exception:  # noqa: BLE001 - 外部依赖异常统一收敛为失败记录
            status, error_code, error_message = "failed", "INTERNAL_ERROR", "任务执行失败"
            markdown = "# 任务执行失败\n\n- 原因：内部错误\n"
        finished = datetime.now(UTC)
        updated = await self._repo.finish_run(
            run,
            status=status,
            finished_at=finished,
            summary_json=summary,
            markdown=markdown,
            error_code=error_code,
            error_message=error_message,
        )
        await self._repo.update_job(
            job,
            last_run_at=finished,
            next_run_at=(
                next_run_after(job.schedule_spec, now=finished) if job.enabled else None
            ),
        )
        await self._notify_webhooks(
            job,
            status=status,
            summary=summary,
            markdown=markdown,
            finished=finished,
        )
        return _run_read(updated)

    async def _notify_webhooks(
        self,
        job: ScheduledJobModel,
        *,
        status: str,
        summary: dict[str, object] | None,
        markdown: str | None,
        finished: datetime,
    ) -> None:
        """订阅开启推送时，把本次结果发到企业所有启用的 Webhook；失败不影响任务记录。"""

        config = job.config_json or {}
        if not config.get("push_webhook"):
            return
        try:
            webhooks = WebhookService(
                self._db,
                enterprise_id=self._scope(),
                cipher=SecretCipher(self._settings.secret_master_key),
                allow_private_hosts=self._settings.app_env == "development",
            )
            await webhooks.notify(
                {
                    "event": f"schedule.{status}",
                    "job": {
                        "id": job.id,
                        "kind": job.kind,
                        "schedule_spec": job.schedule_spec,
                    },
                    "status": status,
                    "title": "自动周报" if job.kind == "weekly_report" else "异常扫描",
                    "summary": summary,
                    "markdown": markdown,
                    "generated_at": finished.isoformat(),
                }
            )
        except Exception:  # noqa: BLE001 - 推送失败不能回滚任务执行结果
            logger.exception("Schedule webhook push failed job_id=%s", job.id)

    async def _run_anomaly_scan(
        self, job: ScheduledJobModel
    ) -> tuple[dict[str, object], str]:
        source = await self._resolve_datasource(job)
        config = job.config_json or {}
        threshold = float(config.get("threshold_pct", 10.0))
        service = build_datasource_service(
            self._db,
            self._settings,
            enterprise_id=self._scope(),
        )
        result = await AnomalyService(
            service, query_timeout_seconds=self._settings.query_timeout_seconds
        ).scan(
            source.id,
            AnomalyScanRequest(threshold_pct=max(0.1, min(threshold, 100.0))),
        )
        summary = {
            "datasource_id": source.id,
            "datasource_name": result.datasource_name,
            "scanned_combinations": result.scanned_combinations,
            "finding_count": len(result.findings),
            "high_severity": len([item for item in result.findings if item.severity == "high"]),
            "skipped": result.skipped,
            "findings": [item.model_dump(mode="json") for item in result.findings[:10]],
        }
        lines = [
            f"# 异常扫描 · {result.datasource_name}",
            "",
            f"- 阈值：{result.threshold_pct}%",
            f"- 扫描组合：{result.scanned_combinations}",
            f"- 发现：{len(result.findings)} 条（高严重度 {summary['high_severity']} 条）",
        ]
        if result.findings:
            lines.append("")
            lines.append("## 发现明细")
            for item in result.findings:
                lines.append(
                    f"- {item.metric_label} × {item.dimension_label}："
                    f"{item.current_label} 较 {item.baseline_label} "
                    f"变化 {item.delta_pct:.2f}%（{item.delta:+.2f}），{item.narrative}"
                )
        if result.skipped:
            lines.append("")
            lines.append("## 未扫描组合")
            lines.extend(f"- {item}" for item in result.skipped)
        return summary, "\n".join(lines) + "\n"

    async def _run_weekly_report(
        self, job: ScheduledJobModel
    ) -> tuple[dict[str, object], str]:
        source = await self._resolve_datasource(job)
        now = datetime.now(UTC)
        since = now - timedelta(days=7)
        stats = (
            await self._db.execute(
                select(
                    func.count(RunModel.id),
                    func.coalesce(func.sum(RunModel.usage_total_tokens), 0),
                    func.coalesce(
                        func.sum(case((RunModel.status == "succeeded", 1), else_=0)),
                        0,
                    ),
                )
                .join(SessionModel, RunModel.session_id == SessionModel.id)
                .where(
                    SessionModel.enterprise_id == self._scope(),
                    RunModel.created_at >= since,
                )
            )
        ).one()
        anomaly_summary: dict[str, object] | None = None
        anomaly_markdown = ""
        try:
            anomaly_summary, anomaly_markdown = await self._run_anomaly_scan(job)
        except AppError as exc:
            anomaly_summary = {"error": exc.message}
            anomaly_markdown = f"异常扫描未完成：{exc.message}"
        summary = {
            "period_start": since.isoformat(),
            "period_end": now.isoformat(),
            "datasource_id": source.id,
            "datasource_name": source.name,
            "run_count": int(stats[0] or 0),
            "tokens_used": int(stats[1] or 0),
            "succeeded_runs": int(stats[2] or 0),
            "anomaly": anomaly_summary,
        }
        lines = [
            f"# 智析 ChatBI 周报 · {now.astimezone(_LOCAL_ZONE):%Y-%m-%d}",
            "",
            f"- 数据源：{source.name}（Schema v{source.schema_revision}）",
            f"- 统计区间：{since.astimezone(_LOCAL_ZONE):%m-%d} 至 "
            f"{now.astimezone(_LOCAL_ZONE):%m-%d}",
            f"- 分析次数：{summary['run_count']}（成功 {summary['succeeded_runs']}）",
            f"- Token 消耗：{summary['tokens_used']}",
            "",
            "## 本周异常",
            "",
            anomaly_markdown.strip() or "本周未执行异常扫描。",
        ]
        return summary, "\n".join(lines) + "\n"

    async def _resolve_datasource(self, job: ScheduledJobModel):
        if job.datasource_id is not None:
            source = await DataSourceRepository(self._db).get(job.datasource_id)
            if source is None or source.enterprise_id != self._scope():
                raise AppError(ErrorCode.DATASOURCE_NOT_FOUND, "数据源不存在", status_code=404)
            return source
        models, _ = await DataSourceRepository(self._db).list(
            offset=0, limit=50, enterprise_id=self._scope()
        )
        for model in models:
            if model.status in {"ready", "schema_ready"}:
                return model
        raise AppError(
            ErrorCode.DATASOURCE_NOT_READY,
            "企业内没有可用于定时扫描的数据源",
            status_code=409,
        )

    async def _validate_datasource(self, datasource_id: str | None) -> None:
        if datasource_id is None:
            return
        source = await DataSourceRepository(self._db).get(datasource_id)
        if source is None or source.enterprise_id != self._scope():
            raise AppError(ErrorCode.DATASOURCE_NOT_FOUND, "数据源不存在", status_code=404)

    async def _get_job(self, job_id: str) -> ScheduledJobModel:
        model = await self._repo.get_job(job_id)
        if model is None or model.enterprise_id != self._scope():
            raise AppError(ErrorCode.SCHEDULE_NOT_FOUND, "定时任务不存在", status_code=404)
        return model


def _job_read(model: ScheduledJobModel) -> ScheduledJobRead:
    return ScheduledJobRead(
        id=model.id,
        kind=model.kind,  # type: ignore[arg-type]
        datasource_id=model.datasource_id,
        schedule_spec=model.schedule_spec,
        config=dict(model.config_json or {}),
        enabled=model.enabled,
        last_run_at=model.last_run_at,
        next_run_at=model.next_run_at,
        created_at=model.created_at,
    )


def _run_read(model) -> ScheduleRunRead:
    return ScheduleRunRead(
        id=model.id,
        job_id=model.job_id,
        status=model.status,  # type: ignore[arg-type]
        started_at=model.started_at,
        finished_at=model.finished_at,
        summary=model.summary_json,
        markdown=model.markdown,
        error_code=model.error_code,
        error_message=model.error_message,
    )
