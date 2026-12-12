"""通用 MCP 客户端：登记、allowlist 校验、超时控制与凭据隔离。

凭据只保存环境变量名，调用时临时读取；不写数据库、不写日志、不出现在响应里。
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from contracts.errors import AppError, ErrorCode
from contracts.mcp import (
    McpServerCreate,
    McpServerListRead,
    McpServerRead,
    McpServerUpdate,
    McpToolCallRead,
    McpToolListRead,
    McpToolRead,
)
from metadata.governance_repository import McpServerRepository
from metadata.models import McpServerModel
from sqlalchemy.ext.asyncio import AsyncSession


class McpServerService:
    """企业 MCP 服务管理；只有 allowlist 中的工具可以被调用。"""

    def __init__(
        self,
        db: AsyncSession,
        *,
        enterprise_id: str | None,
        session_opener: Callable[[McpServerModel], Any] | None = None,
    ) -> None:
        self._db = db
        self._enterprise_id = enterprise_id
        self._repo = McpServerRepository(db)
        self._session_opener = session_opener or _default_session_opener

    def _scope(self) -> str:
        if self._enterprise_id is None:
            raise AppError(ErrorCode.AUTH_REQUIRED, "请先登录后再访问", status_code=401)
        return self._enterprise_id

    async def list(self) -> McpServerListRead:
        models = await self._repo.list_servers(self._scope())
        items = [_server_read(model) for model in models]
        return McpServerListRead(items=items, total=len(items))

    async def create(self, payload: McpServerCreate) -> McpServerRead:
        model = await self._repo.create(
            enterprise_id=self._scope(),
            name=payload.name,
            endpoint=str(payload.endpoint),
            allowed_tools_json=list(dict.fromkeys(payload.allowed_tools)),
            timeout_seconds=payload.timeout_seconds,
            auth_env_key=payload.auth_env_key,
            enabled=payload.enabled,
        )
        return _server_read(model)

    async def update(self, server_id: str, payload: McpServerUpdate) -> McpServerRead:
        model = await self._get(server_id)
        changes: dict[str, Any] = {}
        if payload.allowed_tools is not None:
            changes["allowed_tools_json"] = list(dict.fromkeys(payload.allowed_tools))
        if payload.timeout_seconds is not None:
            changes["timeout_seconds"] = payload.timeout_seconds
        if payload.auth_env_key is not None:
            changes["auth_env_key"] = payload.auth_env_key or None
        if payload.enabled is not None:
            changes["enabled"] = payload.enabled
        updated = await self._repo.update(model, **changes)
        return _server_read(updated)

    async def delete(self, server_id: str) -> bool:
        model = await self._get(server_id)
        await self._repo.delete(model)
        return True

    async def list_tools(self, server_id: str) -> McpToolListRead:
        model = await self._get(server_id)
        self._ensure_enabled(model)
        result = await self._with_session(
            model,
            lambda session: session.list_tools(),
        )
        allowed = set(model.allowed_tools_json or [])
        items = [
            McpToolRead(
                name=tool.name,
                description=getattr(tool, "description", None),
                input_schema=getattr(tool, "inputSchema", None) or {},
            )
            for tool in getattr(result, "tools", [])
            if tool.name in allowed
        ]
        return McpToolListRead(server_id=model.id, items=items, total=len(items))

    async def call_tool(
        self,
        server_id: str,
        tool: str,
        arguments: dict[str, Any],
    ) -> McpToolCallRead:
        model = await self._get(server_id)
        self._ensure_enabled(model)
        if tool not in set(model.allowed_tools_json or []):
            raise AppError(
                ErrorCode.MCP_TOOL_NOT_ALLOWED,
                "该工具不在 MCP 服务白名单中",
                status_code=403,
                details={"tool": tool},
            )
        started = time.monotonic()
        try:
            result = await self._with_session(
                model,
                lambda session: session.call_tool(tool, arguments),
            )
        except AppError:
            raise
        except Exception:
            raise AppError(
                ErrorCode.MCP_CALL_FAILED,
                "MCP 工具调用失败",
                status_code=502,
                details={"tool": tool},
            ) from None
        elapsed_ms = max(0, round((time.monotonic() - started) * 1_000))
        return McpToolCallRead(
            server_id=model.id,
            tool=tool,
            content=_project_content(result),
            is_error=bool(getattr(result, "isError", False)),
            elapsed_ms=elapsed_ms,
        )

    async def _get(self, server_id: str) -> McpServerModel:
        model = await self._repo.get(server_id)
        if model is None or (
            model.enterprise_id is not None and model.enterprise_id != self._scope()
        ):
            raise AppError(ErrorCode.MCP_SERVER_NOT_FOUND, "MCP 服务不存在", status_code=404)
        return model

    @staticmethod
    def _ensure_enabled(model: McpServerModel) -> None:
        if not model.enabled:
            raise AppError(ErrorCode.MCP_CALL_FAILED, "MCP 服务已停用", status_code=409)

    async def _with_session(
        self,
        model: McpServerModel,
        action: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        """在超时预算内打开会话并执行一次操作；任何异常都不泄露凭据。"""

        try:
            async with asyncio.timeout(model.timeout_seconds):
                async with self._session_opener(model) as session:
                    return await action(session)
        except TimeoutError:
            raise AppError(
                ErrorCode.MCP_CALL_FAILED,
                "MCP 调用超时",
                status_code=504,
                details={"timeout_seconds": model.timeout_seconds},
            ) from None


def _server_read(model: McpServerModel) -> McpServerRead:
    return McpServerRead(
        id=model.id,
        name=model.name,
        endpoint=model.endpoint,
        allowed_tools=list(model.allowed_tools_json or []),
        timeout_seconds=model.timeout_seconds,
        auth_env_key=model.auth_env_key,
        has_credential=bool(model.auth_env_key and os.environ.get(model.auth_env_key)),
        enabled=model.enabled,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


@asynccontextmanager
async def _default_session_opener(model: McpServerModel):
    """默认使用 MCP Streamable HTTP；凭据只来自登记的环境变量名。"""

    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    headers: dict[str, str] = {}
    if model.auth_env_key:
        token = os.environ.get(model.auth_env_key, "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
    timeout = float(model.timeout_seconds)
    async with streamablehttp_client(
        model.endpoint,
        headers=headers or None,
        timeout=timeout,
        sse_read_timeout=timeout,
    ) as (read_stream, write_stream, _):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            yield session


def _project_content(result: Any) -> str:
    """把 MCP 返回内容压成纯文本，避免把任意对象直接回传给前端。"""

    parts: list[str] = []
    for item in getattr(result, "content", None) or []:
        text = getattr(item, "text", None)
        if text:
            parts.append(text)
            continue
        data = getattr(item, "data", None)
        if data:
            try:
                parts.append(json.dumps(data, ensure_ascii=False))
            except (TypeError, ValueError):
                parts.append(str(data))
    structured = getattr(result, "structuredContent", None)
    if structured and not parts:
        try:
            parts.append(json.dumps(structured, ensure_ascii=False))
        except (TypeError, ValueError):
            parts.append(str(structured))
    return "\n".join(parts) if parts else "（工具没有返回文本内容）"
