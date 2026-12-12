"""通用 MCP 服务管理 API：登记、工具列表与受控调用。"""

from __future__ import annotations

from typing import Annotated

from application.auth_service import AuthContext
from application.mcp_service import McpServerService
from contracts.api import ApiEnvelope
from contracts.errors import AppError, ErrorCode
from contracts.mcp import (
    McpServerCreate,
    McpServerListRead,
    McpServerRead,
    McpServerUpdate,
    McpToolCallRead,
    McpToolCallRequest,
    McpToolListRead,
)
from fastapi import APIRouter, Depends, Request

from server.dependencies import get_mcp_server_service, require_roles
from server.responses import success_response

router = APIRouter(prefix="/enterprise/mcp-servers", tags=["mcp"])
AdminAuthDep = Annotated[AuthContext | None, Depends(require_roles("enterprise_admin"))]
CallAuthDep = Annotated[
    AuthContext | None,
    Depends(require_roles("enterprise_admin", "analyst")),
]
McpServiceDep = Annotated[McpServerService, Depends(get_mcp_server_service)]


def _require_auth(auth: AuthContext | None) -> AuthContext:
    if auth is None:
        raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
    return auth


@router.get("", response_model=ApiEnvelope[McpServerListRead])
async def list_mcp_servers(
    request: Request,
    service: McpServiceDep,
    auth: AdminAuthDep,
):
    _require_auth(auth)
    return success_response(request, await service.list())


@router.post("", status_code=201, response_model=ApiEnvelope[McpServerRead])
async def create_mcp_server(
    request: Request,
    payload: McpServerCreate,
    service: McpServiceDep,
    auth: AdminAuthDep,
):
    """登记 MCP 服务；凭据只填环境变量名，值不会进入数据库。"""

    _require_auth(auth)
    return success_response(request, await service.create(payload), status_code=201)


@router.patch("/{server_id}", response_model=ApiEnvelope[McpServerRead])
async def update_mcp_server(
    request: Request,
    server_id: str,
    payload: McpServerUpdate,
    service: McpServiceDep,
    auth: AdminAuthDep,
):
    _require_auth(auth)
    return success_response(request, await service.update(server_id, payload))


@router.delete("/{server_id}", response_model=ApiEnvelope[dict[str, bool]])
async def delete_mcp_server(
    request: Request,
    server_id: str,
    service: McpServiceDep,
    auth: AdminAuthDep,
):
    _require_auth(auth)
    return success_response(request, {"deleted": await service.delete(server_id)})


@router.get("/{server_id}/tools", response_model=ApiEnvelope[McpToolListRead])
async def list_mcp_tools(
    request: Request,
    server_id: str,
    service: McpServiceDep,
    auth: AdminAuthDep,
):
    """只返回 allowlist 中的工具，避免暴露服务端全部能力。"""

    _require_auth(auth)
    return success_response(request, await service.list_tools(server_id))


@router.post(
    "/{server_id}/tools/{tool_name}",
    response_model=ApiEnvelope[McpToolCallRead],
)
async def call_mcp_tool(
    request: Request,
    server_id: str,
    tool_name: str,
    payload: McpToolCallRequest,
    service: McpServiceDep,
    auth: CallAuthDep,
):
    """按 allowlist 调用一次 MCP 工具；凭据只在服务端会话内使用。"""

    _require_auth(auth)
    return success_response(
        request,
        await service.call_tool(server_id, tool_name, payload.arguments),
    )
