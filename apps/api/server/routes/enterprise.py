from __future__ import annotations

from datetime import datetime
from typing import Annotated

from application.auth_service import AuthContext, AuthService
from application.enterprise_service import EnterpriseService
from application.governance_service import AccessPolicyService, MetricGrantService
from contracts.api import ApiEnvelope
from contracts.enterprise import (
    ApiKeyCreate,
    ApiKeyCreatedRead,
    ApiKeyListRead,
    EnterpriseUsageRead,
)
from contracts.errors import AppError, ErrorCode
from contracts.policies import (
    AccessPolicyCreate,
    AccessPolicyListRead,
    AccessPolicyRead,
    AccessPolicyUpdate,
    MetricGrantListRead,
    MetricGrantRead,
    MetricGrantUpdate,
)
from fastapi import APIRouter, Depends, Query, Request, Response

from server.dependencies import (
    get_access_policy_service,
    get_auth_service,
    get_enterprise_service,
    get_metric_grant_service,
    require_roles,
)
from server.responses import success_response

router = APIRouter(prefix="/enterprise", tags=["enterprise"])
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
UsageServiceDep = Annotated[EnterpriseService, Depends(get_enterprise_service)]
PolicyServiceDep = Annotated[AccessPolicyService, Depends(get_access_policy_service)]
MetricGrantServiceDep = Annotated[MetricGrantService, Depends(get_metric_grant_service)]

ReadAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst", "viewer")),
]
ExportAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst")),
]
AdminAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin")),
]


def _require_auth(auth: AuthContext | None) -> AuthContext:
    if auth is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return auth


@router.get("/usage", response_model=ApiEnvelope[EnterpriseUsageRead])
async def enterprise_usage(
    request: Request,
    service: UsageServiceDep,
    auth: ReadAuthDep,
):
    """当前企业自然月 Run / Token 用量与剩余配额。"""

    _require_auth(auth)
    return success_response(request, await service.usage())


@router.get("/audit/export")
async def export_enterprise_audit(
    request: Request,
    service: UsageServiceDep,
    auth: ExportAuthDep,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
):
    """导出当前企业 Run 级审计 CSV；不包含 SQL 原文与模型凭据。"""

    _require_auth(auth)
    content = await service.export_audit_csv(start=start, end=end)
    filename = f"audit-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api-keys", response_model=ApiEnvelope[ApiKeyListRead])
async def list_api_keys(
    request: Request,
    service: AuthServiceDep,
    auth: AdminAuthDep,
):
    """列出当前企业 API Key；只返回前缀，不返回明文。"""

    context = _require_auth(auth)
    items = await service.list_api_keys(context.enterprise.id)
    return success_response(
        request, ApiKeyListRead(items=items, total=len(items))
    )


@router.post(
    "/api-keys",
    status_code=201,
    response_model=ApiEnvelope[ApiKeyCreatedRead],
)
async def create_api_key(
    request: Request,
    payload: ApiKeyCreate,
    service: AuthServiceDep,
    auth: AdminAuthDep,
):
    """创建 API Key；明文只在本次响应中出现一次。"""

    context = _require_auth(auth)
    created = await service.create_api_key(
        enterprise_id=context.enterprise.id,
        created_by_user_id=context.user.id,
        payload=payload,
    )
    return success_response(request, created, status_code=201)


@router.delete("/api-keys/{api_key_id}", response_model=ApiEnvelope[dict[str, bool]])
async def revoke_api_key(
    request: Request,
    api_key_id: str,
    service: AuthServiceDep,
    auth: AdminAuthDep,
):
    """撤销 API Key；撤销后立即不可用。"""

    context = _require_auth(auth)
    revoked = await service.revoke_api_key(context.enterprise.id, api_key_id)
    return success_response(request, {"revoked": revoked})


@router.get("/access-policies", response_model=ApiEnvelope[AccessPolicyListRead])
async def list_access_policies(
    request: Request,
    service: PolicyServiceDep,
    auth: AdminAuthDep,
):
    """列出企业行级过滤与列级遮蔽策略。"""

    _require_auth(auth)
    return success_response(request, await service.list())


@router.post(
    "/access-policies",
    status_code=201,
    response_model=ApiEnvelope[AccessPolicyRead],
)
async def create_access_policy(
    request: Request,
    payload: AccessPolicyCreate,
    service: PolicyServiceDep,
    auth: AdminAuthDep,
):
    """创建或覆盖同作用域策略；表达式与列名会按真实 Schema 校验。"""

    _require_auth(auth)
    return success_response(request, await service.create(payload), status_code=201)


@router.patch(
    "/access-policies/{policy_id}",
    response_model=ApiEnvelope[AccessPolicyRead],
)
async def update_access_policy(
    request: Request,
    policy_id: str,
    payload: AccessPolicyUpdate,
    service: PolicyServiceDep,
    auth: AdminAuthDep,
):
    """更新策略；row_filter 传空字符串表示清除行级过滤。"""

    _require_auth(auth)
    return success_response(request, await service.update(policy_id, payload))


@router.delete(
    "/access-policies/{policy_id}",
    response_model=ApiEnvelope[dict[str, bool]],
)
async def delete_access_policy(
    request: Request,
    policy_id: str,
    service: PolicyServiceDep,
    auth: AdminAuthDep,
):
    _require_auth(auth)
    return success_response(request, {"deleted": await service.delete(policy_id)})


@router.get("/metric-grants", response_model=ApiEnvelope[MetricGrantListRead])
async def list_metric_grants(
    request: Request,
    service: MetricGrantServiceDep,
    auth: AdminAuthDep,
):
    """查看指标白名单；没有记录的角色表示不限制指标。"""

    _require_auth(auth)
    return success_response(request, await service.list())


@router.put("/metric-grants", response_model=ApiEnvelope[MetricGrantRead])
async def replace_metric_grants(
    request: Request,
    payload: MetricGrantUpdate,
    service: MetricGrantServiceDep,
    auth: AdminAuthDep,
):
    """替换某个角色在数据源上的指标白名单；空列表表示清除限制。"""

    _require_auth(auth)
    return success_response(request, await service.replace(payload))
