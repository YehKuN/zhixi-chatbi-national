import { requestJson } from "./client";
import type { PageResult, Report, ReportCreate, SharedReport } from "./types";

export function createReport(sessionId: string, payload: ReportCreate): Promise<Report> {
  return requestJson<Report>(`/sessions/${encodeURIComponent(sessionId)}/reports`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listReports(page = 1, pageSize = 20): Promise<PageResult<Report>> {
  const search = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  return requestJson<PageResult<Report>>(`/reports?${search.toString()}`);
}

export function getReport(reportId: string): Promise<Report> {
  return requestJson<Report>(`/reports/${encodeURIComponent(reportId)}`);
}

export function getSharedReport(shareToken: string): Promise<SharedReport> {
  return requestJson<SharedReport>(`/reports/shared/${encodeURIComponent(shareToken)}`);
}
