"""统一语义内核的 HTTP 入口：目录、解析、编译与查询。"""

from __future__ import annotations

from typing import Annotated

from application.semantic_service import SemanticService
from contracts.api import ApiEnvelope
from contracts.errors import AppError
from contracts.semantic import (
    CompiledSemanticQuery,
    ContextPack,
    ContextPackRequest,
    SemanticCatalogRead,
    SemanticCompileRequest,
    SemanticParseResult,
    SemanticQueryRead,
    SemanticQueryRequest,
    SemanticQuestionRequest,
)
from fastapi import APIRouter, Depends, Request
from semantic.errors import SemanticCatalogNotFound, SemanticError

from server.dependencies import get_semantic_service, require_write_role
from server.responses import success_response

router = APIRouter(tags=["semantic"], dependencies=[Depends(require_write_role)])
SemanticServiceDep = Annotated[SemanticService, Depends(get_semantic_service)]


def _app_error(exc: SemanticError) -> AppError:
    status_code = 404 if isinstance(exc, SemanticCatalogNotFound) else 422
    return AppError(exc.code, exc.message, status_code=status_code, details=exc.details)


@router.get(
    "/datasources/{datasource_id}/semantic/catalog",
    response_model=ApiEnvelope[SemanticCatalogRead],
)
async def get_semantic_catalog(
    request: Request,
    datasource_id: str,
    service: SemanticServiceDep,
):
    """返回当前数据源匹配到的认证指标与维度。"""

    try:
        return success_response(request, await service.catalog(datasource_id))
    except SemanticError as exc:
        raise _app_error(exc) from exc


@router.post(
    "/datasources/{datasource_id}/semantic/context",
    response_model=ApiEnvelope[ContextPack],
)
async def build_semantic_context(
    request: Request,
    datasource_id: str,
    payload: ContextPackRequest,
    service: SemanticServiceDep,
):
    """构建受控 Context Pack，返回来源、排序、预算与覆盖检查。"""

    try:
        return success_response(
            request,
            await service.context(
                datasource_id,
                payload.question,
                max_tokens=payload.max_tokens,
            ),
        )
    except SemanticError as exc:
        raise _app_error(exc) from exc


@router.post(
    "/datasources/{datasource_id}/semantic/parse",
    response_model=ApiEnvelope[SemanticParseResult],
)
async def parse_semantic_question(
    request: Request,
    datasource_id: str,
    payload: SemanticQuestionRequest,
    service: SemanticServiceDep,
):
    """把中文问题解析成 MQL；未命中时返回 matched=false，不执行查询。"""

    try:
        return success_response(request, await service.parse(datasource_id, payload.question))
    except SemanticError as exc:
        raise _app_error(exc) from exc


@router.post(
    "/datasources/{datasource_id}/semantic/compile",
    response_model=ApiEnvelope[CompiledSemanticQuery],
)
async def compile_semantic_mql(
    request: Request,
    datasource_id: str,
    payload: SemanticCompileRequest,
    service: SemanticServiceDep,
):
    """只编译 MQL 并返回 SQL 与口径，不执行查询。"""

    try:
        return success_response(request, await service.compile(datasource_id, payload.mql))
    except SemanticError as exc:
        raise _app_error(exc) from exc


@router.post(
    "/datasources/{datasource_id}/semantic/query",
    response_model=ApiEnvelope[SemanticQueryRead],
)
async def run_semantic_query(
    request: Request,
    datasource_id: str,
    payload: SemanticQueryRequest,
    service: SemanticServiceDep,
):
    """编译并只读执行 MQL，返回结果、SQL 与审计号。"""

    try:
        return success_response(
            request,
            await service.query(datasource_id, payload.mql, max_rows=payload.max_rows),
        )
    except SemanticError as exc:
        raise _app_error(exc) from exc


__all__ = ["router"]
