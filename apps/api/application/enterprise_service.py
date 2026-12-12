from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

from contracts.enterprise import EnterpriseUsageRead
from metadata.models import EnterpriseModel, RunModel, SessionModel, SqlAuditLogModel, UserModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


def _month_start(value: datetime) -> datetime:
    return value.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _next_month(value: datetime) -> datetime:
    return (value.replace(day=28) + timedelta(days=4)).replace(day=1)


class EnterpriseService:
    """企业用量、配额视图与审计导出；所有查询强制企业作用域。"""

    def __init__(self, db: AsyncSession, enterprise_id: str | None) -> None:
        self._db = db
        self._enterprise_id = enterprise_id

    def _scope(self) -> str:
        if self._enterprise_id is None:
            raise RuntimeError("企业作用域缺失")
        return self._enterprise_id

    async def usage(self) -> EnterpriseUsageRead:
        enterprise_id = self._scope()
        enterprise = await self._db.get(EnterpriseModel, enterprise_id)
        if enterprise is None:
            raise RuntimeError("企业不存在")
        now = datetime.now(UTC)
        start = _month_start(now)
        end = _next_month(start)
        runs_used, tokens_used = (
            await self._db.execute(
                select(
                    func.count(RunModel.id),
                    func.coalesce(func.sum(RunModel.usage_total_tokens), 0),
                )
                .join(SessionModel, RunModel.session_id == SessionModel.id)
                .where(
                    SessionModel.enterprise_id == enterprise_id,
                    RunModel.created_at >= start,
                    RunModel.created_at < end,
                )
            )
        ).one()
        member_count = await self._db.scalar(
            select(func.count(UserModel.id)).where(
                UserModel.enterprise_id == enterprise_id
            )
        )
        run_quota = enterprise.monthly_run_quota
        token_quota = enterprise.monthly_token_quota
        return EnterpriseUsageRead(
            enterprise_code=enterprise.code,
            period_start=start,
            period_end=end,
            runs_used=int(runs_used or 0),
            tokens_used=int(tokens_used or 0),
            member_count=int(member_count or 0),
            monthly_run_quota=run_quota,
            monthly_token_quota=token_quota,
            remaining_runs=(
                None if run_quota is None else max(run_quota - int(runs_used or 0), 0)
            ),
            remaining_tokens=(
                None
                if token_quota is None
                else max(token_quota - int(tokens_used or 0), 0)
            ),
        )

    async def export_audit_csv(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> str:
        enterprise_id = self._scope()
        stmt = (
            select(
                RunModel.id,
                RunModel.session_id,
                SessionModel.title,
                RunModel.question,
                RunModel.status,
                RunModel.completion_kind,
                RunModel.model_name,
                RunModel.usage_input_tokens,
                RunModel.usage_output_tokens,
                RunModel.usage_total_tokens,
                RunModel.created_at,
                RunModel.finished_at,
                func.count(SqlAuditLogModel.id).label("sql_queries"),
            )
            .join(SessionModel, RunModel.session_id == SessionModel.id)
            .outerjoin(SqlAuditLogModel, SqlAuditLogModel.run_id == RunModel.id)
            .where(SessionModel.enterprise_id == enterprise_id)
            .group_by(RunModel.id)
            .order_by(RunModel.created_at.desc())
            .limit(10_000)
        )
        if start is not None:
            stmt = stmt.where(RunModel.created_at >= start)
        if end is not None:
            stmt = stmt.where(RunModel.created_at < end)
        rows = (await self._db.execute(stmt)).all()
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "run_id",
                "session_id",
                "session_title",
                "question",
                "status",
                "completion_kind",
                "model_name",
                "input_tokens",
                "output_tokens",
                "total_tokens",
                "sql_queries",
                "created_at",
                "finished_at",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row.id,
                    row.session_id,
                    row.title,
                    row.question,
                    row.status,
                    row.completion_kind or "",
                    row.model_name,
                    row.usage_input_tokens or 0,
                    row.usage_output_tokens or 0,
                    row.usage_total_tokens or 0,
                    row.sql_queries or 0,
                    row.created_at.isoformat() if row.created_at else "",
                    row.finished_at.isoformat() if row.finished_at else "",
                ]
            )
        return "\ufeff" + buffer.getvalue()
