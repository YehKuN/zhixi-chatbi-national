from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from contracts.answer_materials import AnswerEvidenceSnapshot
from contracts.status import MessageRole


class SessionCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    selected_datasource_id: str | None = Field(default=None, max_length=120)


class SessionUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    selected_datasource_id: str | None = Field(default=None, max_length=120)


class SessionBranchRequest(BaseModel):
    """从一个已完成的 Run 创建分支会话。"""

    model_config = ConfigDict(extra="forbid")

    from_run_id: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, min_length=1, max_length=200)


class SessionRead(BaseModel):
    id: str
    title: str
    selected_datasource_id: str | None
    parent_session_id: str | None = None
    branched_from_run_id: str | None = None
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime | None


class MessageRead(BaseModel):
    """会话历史中的一条已保存消息，不附带运行时上下文或原始结果。"""

    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    run_id: str | None
    role: MessageRole
    content_text: str
    answer_evidence_refs: list[str] | None
    answer_evidence_snapshot: AnswerEvidenceSnapshot | None
    position: int = Field(ge=1)
    created_at: datetime
