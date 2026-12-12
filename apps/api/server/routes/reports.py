"""报告工作台 API：保存 Run 回答、列出报告与只读分享。"""

from __future__ import annotations

from typing import Annotated

from application.reports import ReportService
from contracts.api import ApiEnvelope, Page, PageResult
from contracts.reports import ReportCreate, ReportRead, SharedReportRead
from fastapi import APIRouter, Depends, Query, Request

from server.dependencies import (
    get_report_service,
    get_shared_report_service,
    require_write_role,
)
from server.responses import success_response

router = APIRouter(tags=["reports"], dependencies=[Depends(require_write_role)])
ReportServiceDep = Annotated[ReportService, Depends(get_report_service)]
SharedReportServiceDep = Annotated[ReportService, Depends(get_shared_report_service)]


@router.post(
    "/sessions/{session_id}/reports",
    status_code=201,
    response_model=ApiEnvelope[ReportRead],
)
async def create_report(
    request: Request,
    session_id: str,
    payload: ReportCreate,
    service: ReportServiceDep,
):
    """把会话内一个已完成的 Run 固化为报告快照。"""

    return success_response(request, await service.create(session_id, payload), status_code=201)


@router.get("/reports", response_model=ApiEnvelope[PageResult[ReportRead]])
async def list_reports(
    request: Request,
    service: ReportServiceDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    """分页返回当前企业已保存的报告。"""

    return success_response(
        request,
        await service.list(Page(page=page, page_size=page_size)),
    )


@router.get("/reports/{report_id}", response_model=ApiEnvelope[ReportRead])
async def get_report(
    request: Request,
    report_id: str,
    service: ReportServiceDep,
):
    """读取报告详情；分享 token 也在这里返回。"""

    return success_response(request, await service.get(report_id))


@router.get(
    "/reports/shared/{share_token}",
    response_model=ApiEnvelope[SharedReportRead],
)
async def get_shared_report(
    request: Request,
    share_token: str,
    service: SharedReportServiceDep,
):
    """匿名只读分享页：仅返回标题、正文、证据与时间。"""

    return success_response(request, await service.get_shared(share_token))
