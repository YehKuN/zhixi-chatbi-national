"""报告工作台：把已完成 Run 的回答固化为报告快照，并支持只读分享。"""

from __future__ import annotations

import secrets

from contracts.answer_materials import AnswerEvidenceSnapshot
from contracts.api import Page, PageResult
from contracts.errors import AppError, ErrorCode
from contracts.ids import make_id
from contracts.reports import ReportCreate, ReportRead, SharedReportRead
from contracts.status import RunStatus
from metadata.models import ReportModel, SessionModel
from metadata.repositories import MessageRepository, ReportRepository, RunRepository
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _evidence(raw: dict[str, object] | None) -> AnswerEvidenceSnapshot | None:
    """历史消息里的证据快照可能来自旧版本，无法通过校验时先按无证据保存。"""

    if raw is None:
        return None
    try:
        return AnswerEvidenceSnapshot.model_validate(raw)
    except ValidationError:
        return None


def _to_report_read(model: ReportModel) -> ReportRead:
    return ReportRead(
        id=model.id,
        session_id=model.session_id,
        run_id=model.run_id,
        datasource_id=model.datasource_id,
        title=model.title,
        content_md=model.content_md,
        evidence=_evidence(model.evidence_json),
        share_token=model.share_token,
        created_at=model.created_at,
    )


class ReportService:
    """报告快照只能由本企业的已完成 Run 生成，读取默认按企业隔离。"""

    def __init__(self, db: AsyncSession, *, enterprise_id: str | None = None) -> None:
        self._db = db
        self._enterprise_id = enterprise_id

    async def create(self, session_id: str, payload: ReportCreate) -> ReportRead:
        """从会话内一个已完成 Run 的最终回答生成不可变报告快照。"""

        session = await self._get_session(session_id)
        run = await RunRepository(self._db).get(payload.run_id)
        if run is None or run.session_id != session.id:
            raise AppError(
                ErrorCode.RUN_NOT_FOUND,
                "Run 不存在或不属于当前会话",
                status_code=404,
                details={"run_id": payload.run_id},
            )
        if run.status != RunStatus.SUCCEEDED.value or run.assistant_message_id is None:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "只能保存已完成的 Run 为报告",
                status_code=409,
                details={"run_id": run.id, "status": run.status},
            )
        assistant = await MessageRepository(self._db).get(run.assistant_message_id)
        if assistant is None or not assistant.content_text.strip():
            raise AppError(
                ErrorCode.RUN_NOT_FOUND,
                "Run 的答案消息不存在",
                status_code=404,
                details={"run_id": run.id},
            )
        title = (payload.title or run.question).strip()[:200] or "未命名报告"
        model = await ReportRepository(self._db).create(
            report_id=make_id("report"),
            enterprise_id=session.enterprise_id or self._enterprise_id,
            session_id=session.id,
            run_id=run.id,
            datasource_id=run.datasource_id,
            title=title,
            content_md=assistant.content_text.strip(),
            evidence=assistant.answer_evidence_snapshot_json,
            share_token=secrets.token_urlsafe(24),
        )
        return _to_report_read(model)

    async def list(self, page: Page) -> PageResult[ReportRead]:
        """按创建时间倒序返回当前企业的报告。"""

        items, total = await ReportRepository(self._db).list(
            offset=page.offset,
            limit=page.page_size,
            enterprise_id=self._enterprise_id,
        )
        return PageResult(
            items=[_to_report_read(item) for item in items],
            total=total,
            page=page.page,
            page_size=page.page_size,
        )

    async def get(self, report_id: str) -> ReportRead:
        model = await self._get_model(report_id)
        return _to_report_read(model)

    async def get_shared(self, share_token: str) -> SharedReportRead:
        """分享页只暴露标题、正文、证据与时间，不返回任何内部 ID。"""

        model = await ReportRepository(self._db).get_by_share_token(share_token)
        if model is None:
            raise AppError(ErrorCode.REPORT_NOT_FOUND, "报告不存在或分享已失效", status_code=404)
        return SharedReportRead(
            title=model.title,
            content_md=model.content_md,
            evidence=_evidence(model.evidence_json),
            created_at=model.created_at,
        )

    async def _get_session(self, session_id: str) -> SessionModel:
        session = await self._db.scalar(
            select(SessionModel).where(SessionModel.id == session_id)
        )
        if session is None or (
            self._enterprise_id is not None
            and session.enterprise_id != self._enterprise_id
        ):
            raise AppError(
                ErrorCode.SESSION_NOT_FOUND,
                "会话不存在",
                status_code=404,
                details={"session_id": session_id},
            )
        return session

    async def _get_model(self, report_id: str) -> ReportModel:
        model = await ReportRepository(self._db).get(report_id)
        if model is None or (
            self._enterprise_id is not None
            and model.enterprise_id != self._enterprise_id
        ):
            raise AppError(
                ErrorCode.REPORT_NOT_FOUND,
                "报告不存在",
                status_code=404,
                details={"report_id": report_id},
            )
        return model
