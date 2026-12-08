"""报告工作台：把一次已完成 Run 的回答固化为可保存、可分享的报告。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from contracts.answer_materials import AnswerEvidenceSnapshot


class ReportCreate(BaseModel):
    """从会话内的一个已完成 Run 生成报告快照。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    run_id: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=200)


class ReportRead(BaseModel):
    """企业内的报告详情；share_token 只用于生成只读分享链接。"""

    id: str
    session_id: str | None
    run_id: str | None
    datasource_id: str | None
    title: str
    content_md: str
    evidence: AnswerEvidenceSnapshot | None
    share_token: str
    created_at: datetime


class SharedReportRead(BaseModel):
    """匿名分享页可见的最小报告投影，不暴露会话、数据源和内部 ID。"""

    title: str
    content_md: str
    evidence: AnswerEvidenceSnapshot | None
    created_at: datetime
