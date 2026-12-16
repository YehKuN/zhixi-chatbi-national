"""个人中心 API：关注、预警监控与检查历史。"""

from __future__ import annotations

from typing import Annotated

from application.personal_service import PersonalService
from contracts.api import ApiEnvelope
from contracts.personal import (
    FavoriteCreate,
    FavoriteListRead,
    FavoriteRead,
    MeSummaryRead,
    MonitorCreate,
    MonitorListRead,
    MonitorRead,
    MonitorRunListRead,
    MonitorRunRead,
    MonitorUpdate,
)
from fastapi import APIRouter, Depends, Query, Request

from server.dependencies import get_personal_service
from server.responses import success_response

router = APIRouter(prefix="/me", tags=["me"])
PersonalServiceDep = Annotated[PersonalService, Depends(get_personal_service)]


@router.get("/summary", response_model=ApiEnvelope[MeSummaryRead])
async def get_summary(request: Request, service: PersonalServiceDep):
    return success_response(request, await service.summary())


@router.get("/favorites", response_model=ApiEnvelope[FavoriteListRead])
async def list_favorites(
    request: Request,
    service: PersonalServiceDep,
    target_type: str | None = Query(default=None),
):
    return success_response(request, await service.list_favorites(target_type))


@router.post("/favorites", status_code=201, response_model=ApiEnvelope[FavoriteRead])
async def create_favorite(
    request: Request,
    payload: FavoriteCreate,
    service: PersonalServiceDep,
):
    """重复关注同一目标时返回已有记录，不报错。"""

    return success_response(request, await service.add_favorite(payload), status_code=201)


@router.delete("/favorites/{favorite_id}", response_model=ApiEnvelope[dict[str, bool]])
async def delete_favorite(
    request: Request,
    favorite_id: str,
    service: PersonalServiceDep,
):
    return success_response(request, {"deleted": await service.delete_favorite(favorite_id)})


@router.get("/monitors", response_model=ApiEnvelope[MonitorListRead])
async def list_monitors(request: Request, service: PersonalServiceDep):
    return success_response(request, await service.list_monitors())


@router.post("/monitors", status_code=201, response_model=ApiEnvelope[MonitorRead])
async def create_monitor(
    request: Request,
    payload: MonitorCreate,
    service: PersonalServiceDep,
):
    return success_response(request, await service.create_monitor(payload), status_code=201)


@router.patch("/monitors/{monitor_id}", response_model=ApiEnvelope[MonitorRead])
async def update_monitor(
    request: Request,
    monitor_id: str,
    payload: MonitorUpdate,
    service: PersonalServiceDep,
):
    return success_response(request, await service.update_monitor(monitor_id, payload))


@router.delete("/monitors/{monitor_id}", response_model=ApiEnvelope[dict[str, bool]])
async def delete_monitor(
    request: Request,
    monitor_id: str,
    service: PersonalServiceDep,
):
    return success_response(request, {"deleted": await service.delete_monitor(monitor_id)})


@router.post("/monitors/{monitor_id}/check", response_model=ApiEnvelope[MonitorRunRead])
async def check_monitor(
    request: Request,
    monitor_id: str,
    service: PersonalServiceDep,
):
    """立即执行一次检查，方便验收与手动确认，不改变调度节奏。"""

    return success_response(request, await service.check_monitor(monitor_id))


@router.get("/monitors/{monitor_id}/runs", response_model=ApiEnvelope[MonitorRunListRead])
async def list_monitor_runs(
    request: Request,
    monitor_id: str,
    service: PersonalServiceDep,
    limit: int = Query(default=20, ge=1, le=100),
):
    return success_response(request, await service.list_runs(monitor_id, limit=limit))
