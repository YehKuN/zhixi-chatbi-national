/** 企业治理：访问策略、指标授权、MCP 服务与定时任务。 */

import { requestJson } from "./client";

export type AccessRole = "enterprise_admin" | "analyst" | "viewer";

export interface AccessPolicy {
  id: string;
  datasource_id: string | null;
  role: AccessRole;
  table_name: string | null;
  row_filter: string | null;
  mask_columns: string[];
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface AccessPolicyList {
  items: AccessPolicy[];
  total: number;
}

export interface MetricGrant {
  role: AccessRole;
  datasource_id: string | null;
  allowed_metrics: string[];
}

export interface MetricGrantList {
  items: MetricGrant[];
  total: number;
}

export interface McpServerSummary {
  id: string;
  name: string;
  endpoint: string;
  allowed_tools: string[];
  timeout_seconds: number;
  auth_env_key: string | null;
  has_credential: boolean;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface McpServerList {
  items: McpServerSummary[];
  total: number;
}

export interface McpToolCallResult {
  server_id: string;
  tool: string;
  content: string;
  is_error: boolean;
  elapsed_ms: number;
}

export interface ScheduledJob {
  id: string;
  kind: "anomaly_scan" | "weekly_report";
  datasource_id: string | null;
  schedule_spec: string;
  config: Record<string, unknown>;
  enabled: boolean;
  last_run_at: string | null;
  next_run_at: string | null;
  created_at: string;
}

export interface ScheduledJobList {
  items: ScheduledJob[];
  total: number;
}

export interface ScheduleRun {
  id: string;
  job_id: string;
  status: "running" | "succeeded" | "failed";
  started_at: string;
  finished_at: string | null;
  summary: Record<string, unknown> | null;
  markdown: string | null;
  error_code: string | null;
  error_message: string | null;
}

export interface ScheduleRunList {
  items: ScheduleRun[];
  total: number;
}

export function listAccessPolicies(): Promise<AccessPolicyList> {
  return requestJson<AccessPolicyList>("/enterprise/access-policies");
}

export function createAccessPolicy(payload: {
  role: AccessRole;
  datasource_id: string | null;
  table_name: string | null;
  row_filter: string | null;
  mask_columns: string[];
}): Promise<AccessPolicy> {
  return requestJson<AccessPolicy>("/enterprise/access-policies", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteAccessPolicy(policyId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(
    `/enterprise/access-policies/${encodeURIComponent(policyId)}`,
    { method: "DELETE" },
  );
}

export function listMetricGrants(): Promise<MetricGrantList> {
  return requestJson<MetricGrantList>("/enterprise/metric-grants");
}

export function replaceMetricGrants(payload: {
  datasource_id: string | null;
  role: AccessRole;
  allowed_metrics: string[];
}): Promise<MetricGrant> {
  return requestJson<MetricGrant>("/enterprise/metric-grants", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function listMcpServers(): Promise<McpServerList> {
  return requestJson<McpServerList>("/enterprise/mcp-servers");
}

export function createMcpServer(payload: {
  name: string;
  endpoint: string;
  allowed_tools: string[];
  timeout_seconds: number;
  auth_env_key: string | null;
}): Promise<McpServerSummary> {
  return requestJson<McpServerSummary>("/enterprise/mcp-servers", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteMcpServer(serverId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(
    `/enterprise/mcp-servers/${encodeURIComponent(serverId)}`,
    { method: "DELETE" },
  );
}

export function callMcpTool(
  serverId: string,
  tool: string,
  args: Record<string, unknown>,
): Promise<McpToolCallResult> {
  return requestJson<McpToolCallResult>(
    `/enterprise/mcp-servers/${encodeURIComponent(serverId)}/tools/${encodeURIComponent(tool)}`,
    { method: "POST", body: JSON.stringify({ arguments: args }) },
  );
}

export function listSchedules(): Promise<ScheduledJobList> {
  return requestJson<ScheduledJobList>("/enterprise/schedules");
}

export function createSchedule(payload: {
  kind: "anomaly_scan" | "weekly_report";
  datasource_id: string | null;
  schedule_spec: string;
  config: Record<string, unknown>;
}): Promise<ScheduledJob> {
  return requestJson<ScheduledJob>("/enterprise/schedules", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteSchedule(jobId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(
    `/enterprise/schedules/${encodeURIComponent(jobId)}`,
    { method: "DELETE" },
  );
}

export function updateSchedule(
  jobId: string,
  payload: {
    schedule_spec?: string;
    datasource_id?: string | null;
    config?: Record<string, unknown>;
    enabled?: boolean;
  },
): Promise<ScheduledJob> {
  return requestJson<ScheduledJob>(
    `/enterprise/schedules/${encodeURIComponent(jobId)}`,
    { method: "PATCH", body: JSON.stringify(payload) },
  );
}

export function runScheduleNow(jobId: string): Promise<ScheduleRun> {
  return requestJson<ScheduleRun>(`/enterprise/schedules/${encodeURIComponent(jobId)}/run`, {
    method: "POST",
  });
}

export function listScheduleRuns(jobId: string, limit = 10): Promise<ScheduleRunList> {
  return requestJson<ScheduleRunList>(
    `/enterprise/schedules/${encodeURIComponent(jobId)}/runs?limit=${limit}`,
  );
}
