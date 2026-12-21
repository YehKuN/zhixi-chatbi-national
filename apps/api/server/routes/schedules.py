"""企业定时任务 API：异常扫描与自动周报的配置、触发与运行历史。"""

from __future__ import annotations

from typing import Annotated

from application.auth_service import AuthContext
from application.schedule_service import ScheduleService
from contracts.api import ApiEnvelope
from contracts.errors import AppError, ErrorCode
from contracts.scheduling import (
    ScheduledJobCreate,
    ScheduledJobListRead,
    ScheduledJobRead,
    ScheduledJobUpdate,
    ScheduleRunListRead,
    ScheduleRunRead,
)
from fastapi import APIRouter, Depends, Query, Request

from server.dependencies import get_schedule_service, require_roles
from server.responses import success_response

router = APIRouter(prefix="/enterprise/schedules", tags=["schedules"])
# 订阅属于业务用户能力：管理员与分析师可创建/执行，查看者只读。
AdminAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst")),
]
ReadAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst", "viewer")),
]
ScheduleServiceDep = Annotated[ScheduleService, Depends(get_schedule_service)]


def _require_auth(auth: AuthContext | None) -> AuthContext:
    if auth is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return auth


@router.get("", response_model=ApiEnvelope[ScheduledJobListRead])
async def list_schedules(
    request: Request,
    service: ScheduleServiceDep,
    auth: ReadAuthDep,
):
    _require_auth(auth)
    return success_response(request, await service.list_jobs())


@router.post("", status_code=201, response_model=ApiEnvelope[ScheduledJobRead])
async def create_schedule(
    request: Request,
    payload: ScheduledJobCreate,
    service: ScheduleServiceDep,
    auth: AdminAuthDep,
):
    """创建定时任务；表达式仅支持 every / daily / weekly 三种写法。"""

    _require_auth(auth)
    return success_response(request, await service.create_job(payload), status_code=201)


@router.patch("/{job_id}", response_model=ApiEnvelope[ScheduledJobRead])
async def update_schedule(
    request: Request,
    job_id: str,
    payload: ScheduledJobUpdate,
    service: ScheduleServiceDep,
    auth: AdminAuthDep,
):
    _require_auth(auth)
    return success_response(request, await service.update_job(job_id, payload))


@router.delete("/{job_id}", response_model=ApiEnvelope[dict[str, bool]])
async def delete_schedule(
    request: Request,
    job_id: str,
    service: ScheduleServiceDep,
    auth: AdminAuthDep,
):
    _require_auth(auth)
    return success_response(request, {"deleted": await service.delete_job(job_id)})


@router.post("/{job_id}/run", response_model=ApiEnvelope[ScheduleRunRead])
async def run_schedule_now(
    request: Request,
    job_id: str,
    service: ScheduleServiceDep,
    auth: AdminAuthDep,
):
    """立即执行一次并返回运行记录，不改变原定下一次执行时间语义。"""

    _require_auth(auth)
    return success_response(request, await service.run_now(job_id))


@router.get("/{job_id}/runs", response_model=ApiEnvelope[ScheduleRunListRead])
async def list_schedule_runs(
    request: Request,
    job_id: str,
    service: ScheduleServiceDep,
    auth: ReadAuthDep,
    limit: int = Query(default=20, ge=1, le=100),
):
    _require_auth(auth)
    return success_response(request, await service.list_runs(job_id, limit=limit))
