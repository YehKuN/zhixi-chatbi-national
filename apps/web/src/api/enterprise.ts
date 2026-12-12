/** 企业治理：本月用量、审计导出与 API Key 管理。 */

import { requestBinary, requestJson } from "./client";

export type ApiKeyScope = "read" | "write";

export interface EnterpriseUsage {
  enterprise_code: string;
  period_start: string;
  period_end: string;
  runs_used: number;
  tokens_used: number;
  member_count: number;
  monthly_run_quota: number | null;
  monthly_token_quota: number | null;
  remaining_runs: number | null;
  remaining_tokens: number | null;
}

export interface ApiKeySummary {
  id: string;
  name: string;
  prefix: string;
  scopes: ApiKeyScope[];
  created_at: string;
  last_used_at: string | null;
  expires_at: string | null;
  revoked_at: string | null;
}

export interface ApiKeyCreated extends ApiKeySummary {
  key: string;
}

export interface ApiKeyList {
  items: ApiKeySummary[];
  total: number;
}

export function getEnterpriseUsage(): Promise<EnterpriseUsage> {
  return requestJson<EnterpriseUsage>("/enterprise/usage");
}

export function listApiKeys(): Promise<ApiKeyList> {
  return requestJson<ApiKeyList>("/enterprise/api-keys");
}

export function createApiKey(payload: {
  name: string;
  scopes: ApiKeyScope[];
}): Promise<ApiKeyCreated> {
  return requestJson<ApiKeyCreated>("/enterprise/api-keys", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function revokeApiKey(apiKeyId: string): Promise<{ revoked: boolean }> {
  return requestJson<{ revoked: boolean }>(
    `/enterprise/api-keys/${encodeURIComponent(apiKeyId)}`,
    { method: "DELETE" },
  );
}

export function downloadAuditCsv(): Promise<{ blob: Blob; filename: string | null }> {
  return requestBinary("/enterprise/audit/export").then((result) => ({
    blob: result.blob,
    filename: result.filename,
  }));
}
