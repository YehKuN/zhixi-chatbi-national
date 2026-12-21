"""企业 Webhook 配置 API：所有角色可读脱敏列表，增删改与测试推送仅企业管理员。"""

from __future__ import annotations

from typing import Annotated

from application.webhook_service import WebhookService
from contracts.api import ApiEnvelope
from contracts.webhooks import (
    WebhookCreate,
    WebhookListRead,
    WebhookRead,
    WebhookTestRead,
    WebhookUpdate,
)
from fastapi import APIRouter, Depends, Request

from server.dependencies import get_webhook_service, require_roles
from server.responses import success_response

router = APIRouter(prefix="/enterprise/webhooks", tags=["webhooks"])
WebhookServiceDep = Annotated[WebhookService, Depends(get_webhook_service)]
ReadGuard = [Depends(require_roles("enterprise_admin", "analyst", "viewer"))]
AdminGuard = [Depends(require_roles("enterprise_admin"))]


@router.get("", response_model=ApiEnvelope[WebhookListRead], dependencies=ReadGuard)
async def list_webhooks(request: Request, service: WebhookServiceDep):
    """脱敏列表对全部已登录角色可见，供订阅页展示推送通道。"""

    return success_response(request, await service.list())


@router.post(
    "",
    status_code=201,
    response_model=ApiEnvelope[WebhookRead],
    dependencies=AdminGuard,
)
async def create_webhook(
    request: Request,
    payload: WebhookCreate,
    service: WebhookServiceDep,
):
    return success_response(request, await service.create(payload), status_code=201)


@router.patch(
    "/{webhook_id}",
    response_model=ApiEnvelope[WebhookRead],
    dependencies=AdminGuard,
)
async def update_webhook(
    request: Request,
    webhook_id: str,
    payload: WebhookUpdate,
    service: WebhookServiceDep,
):
    return success_response(request, await service.update(webhook_id, payload))


@router.delete(
    "/{webhook_id}",
    response_model=ApiEnvelope[dict[str, bool]],
    dependencies=AdminGuard,
)
async def delete_webhook(
    request: Request,
    webhook_id: str,
    service: WebhookServiceDep,
):
    return success_response(request, {"deleted": await service.delete(webhook_id)})


@router.post(
    "/{webhook_id}/test",
    response_model=ApiEnvelope[WebhookTestRead],
    dependencies=AdminGuard,
)
async def test_webhook(
    request: Request,
    webhook_id: str,
    service: WebhookServiceDep,
):
    """发一条固定样例消息，用于验证地址是否可达。"""

    return success_response(request, await service.test(webhook_id))
