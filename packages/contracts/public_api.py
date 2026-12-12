from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from contracts.status import RunStatus


class PublicAskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2_000)
    datasource_id: str | None = Field(default=None, max_length=120)
    session_id: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=200)
    idempotency_key: str | None = Field(default=None, max_length=120)


class PublicAskRead(BaseModel):
    session_id: str
    run_id: str
    status: RunStatus
