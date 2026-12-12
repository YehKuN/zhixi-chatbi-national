from __future__ import annotations

from typing import Annotated

from application.auth_service import AuthContext
from application.sessions import SessionService
from contracts.api import ApiEnvelope
from contracts.errors import AppError, ErrorCode
from contracts.ids import make_id
from contracts.public_api import PublicAskRead, PublicAskRequest
from contracts.runs import RunArtifactRead, RunCreate, RunRead
from contracts.sessions import SessionCreate
from fastapi import APIRouter, Depends, Request
from runtime.run_history_service import RunHistoryService
from runtime.run_service import RunService

from server.dependencies import (
    get_run_history_service,
    get_run_service,
    get_session_service,
    require_roles,
)
from server.responses import success_response

router = APIRouter(prefix="/v1", tags=["public-api"])
WriteAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst")),
]
ReadAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst", "viewer")),
]
SessionServiceDep = Annotated[SessionService, Depends(get_session_service)]
RunServiceDep = Annotated[RunService, Depends(get_run_service)]
HistoryServiceDep = Annotated[RunHistoryService, Depends(get_run_history_service)]


@router.post("/ask", status_code=202, response_model=ApiEnvelope[PublicAskRead])
async def public_ask(
    request: Request,
    payload: PublicAskRequest,
    auth: WriteAuthDep,
    sessions: SessionServiceDep,
    runs: RunServiceDep,
):
    """API Key / 登录令牌驱动的问数入口；可复用会话或按数据源新建会话。"""

    if auth is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    if payload.session_id:
        session_id = payload.session_id
        await sessions.get(session_id)
    else:
        if not payload.datasource_id:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "新建会话时必须提供 datasource_id",
                status_code=422,
            )
        session = await sessions.create(
            SessionCreate(
                title=(payload.title or payload.question)[:200],
                selected_datasource_id=payload.datasource_id,
            )
        )
        session_id = session.id
    accepted = await runs.create(
        session_id,
        RunCreate(
            question=payload.question,
            idempotency_key=payload.idempotency_key or make_id("api"),
        ),
    )
    return success_response(
        request,
        PublicAskRead(
            session_id=accepted.session_id,
            run_id=accepted.run_id,
            status=accepted.status,
        ),
        status_code=202,
    )


@router.get("/runs/{run_id}", response_model=ApiEnvelope[RunRead])
async def public_get_run(
    request: Request,
    run_id: str,
    runs: RunServiceDep,
    auth: ReadAuthDep,
):
    """查询 Run 状态与最终结果；企业作用域由依赖注入保证。"""

    del auth
    return success_response(request, await runs.get(run_id))


@router.get(
    "/runs/{run_id}/artifacts",
    response_model=ApiEnvelope[list[RunArtifactRead]],
)
async def public_list_artifacts(
    request: Request,
    run_id: str,
    history: HistoryServiceDep,
    auth: ReadAuthDep,
):
    """列出 Run 产物（图表、表格、CSV 等）。"""

    del auth
    return success_response(request, await history.list_artifacts(run_id))
