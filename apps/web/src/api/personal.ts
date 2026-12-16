import { requestJson } from "./client";

export type FavoriteTarget = "alert" | "report" | "session";
export type MonitorState = "active" | "paused";
export type MonitorStatus = "ok" | "changed" | "resolved" | "failed";

export interface FavoriteRead {
  id: string;
  target_type: FavoriteTarget;
  target_key: string;
  title: string;
  subtitle: string | null;
  meta: Record<string, unknown> | null;
  created_at: string;
}

export interface FavoriteListRead {
  items: FavoriteRead[];
  total: number;
}

export interface MonitorRead {
  id: string;
  datasource_id: string;
  datasource_name: string | null;
  alert_code: string;
  alert_subject: string | null;
  title: string;
  threshold_pct: number;
  schedule_spec: string;
  state: MonitorState;
  last_status: MonitorStatus | null;
  last_value: number | null;
  last_detail: string | null;
  last_checked_at: string | null;
  created_at: string;
}

export interface MonitorListRead {
  items: MonitorRead[];
  total: number;
}

export interface MonitorRunRead {
  id: string;
  monitor_id: string;
  status: MonitorStatus;
  summary: string | null;
  value: number | null;
  created_at: string;
}

export interface MeSummaryRead {
  favorites: { alert: number; report: number; session: number };
  monitors_active: number;
  monitors_changed: number;
  last_change_at: string | null;
}

export interface WebhookRead {
  id: string;
  name: string;
  url_masked: string;
  enabled: boolean;
  last_status: string | null;
  last_error: string | null;
  last_sent_at: string | null;
  created_at: string;
}

export interface WebhookListRead {
  items: WebhookRead[];
  total: number;
}

export interface WebhookTestRead {
  ok: boolean;
  status_code: number | null;
  elapsed_ms: number;
  error: string | null;
}

export interface FavoritePayload {
  target_type: FavoriteTarget;
  target_key: string;
  title: string;
  subtitle?: string | null;
  meta?: Record<string, unknown> | null;
}

export interface MonitorPayload {
  datasource_id: string;
  alert_code: string;
  alert_subject: string;
  title: string;
  threshold_pct: number;
  schedule_spec: string;
}

export function getMeSummary(): Promise<MeSummaryRead> {
  return requestJson<MeSummaryRead>("/me/summary");
}

export function listFavorites(targetType?: FavoriteTarget): Promise<FavoriteListRead> {
  const query = targetType ? `?target_type=${targetType}` : "";
  return requestJson<FavoriteListRead>(`/me/favorites${query}`);
}

export function addFavorite(payload: FavoritePayload): Promise<FavoriteRead> {
  return requestJson<FavoriteRead>("/me/favorites", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteFavorite(favoriteId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/me/favorites/${favoriteId}`, {
    method: "DELETE",
  });
}

export function listMonitors(): Promise<MonitorListRead> {
  return requestJson<MonitorListRead>("/me/monitors");
}

export function createMonitor(payload: MonitorPayload): Promise<MonitorRead> {
  return requestJson<MonitorRead>("/me/monitors", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateMonitor(
  monitorId: string,
  payload: { state?: MonitorState; threshold_pct?: number; schedule_spec?: string },
): Promise<MonitorRead> {
  return requestJson<MonitorRead>(`/me/monitors/${encodeURIComponent(monitorId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteMonitor(monitorId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/me/monitors/${encodeURIComponent(monitorId)}`, {
    method: "DELETE",
  });
}

export function checkMonitor(monitorId: string): Promise<MonitorRunRead> {
  return requestJson<MonitorRunRead>(`/me/monitors/${encodeURIComponent(monitorId)}/check`, {
    method: "POST",
  });
}

export function listMonitorRuns(monitorId: string, limit = 20): Promise<{ items: MonitorRunRead[]; total: number }> {
  return requestJson<{ items: MonitorRunRead[]; total: number }>(
    `/me/monitors/${encodeURIComponent(monitorId)}/runs?limit=${limit}`,
  );
}

export function listWebhooks(): Promise<WebhookListRead> {
  return requestJson<WebhookListRead>("/enterprise/webhooks");
}

export function createWebhook(payload: {
  name: string;
  url: string;
  enabled?: boolean;
}): Promise<WebhookRead> {
  return requestJson<WebhookRead>("/enterprise/webhooks", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateWebhook(
  webhookId: string,
  payload: { name?: string; url?: string; enabled?: boolean },
): Promise<WebhookRead> {
  return requestJson<WebhookRead>(`/enterprise/webhooks/${encodeURIComponent(webhookId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteWebhook(webhookId: string): Promise<{ deleted: boolean }> {
  return requestJson<{ deleted: boolean }>(`/enterprise/webhooks/${encodeURIComponent(webhookId)}`, {
    method: "DELETE",
  });
}

export function testWebhook(webhookId: string): Promise<WebhookTestRead> {
  return requestJson<WebhookTestRead>(
    `/enterprise/webhooks/${encodeURIComponent(webhookId)}/test`,
    { method: "POST" },
  );
}
