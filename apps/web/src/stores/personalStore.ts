import { computed, ref } from "vue";
import { defineStore } from "pinia";

import {
  addFavorite as addFavoriteRequest,
  checkMonitor as checkMonitorRequest,
  createMonitor as createMonitorRequest,
  deleteFavorite as deleteFavoriteRequest,
  deleteMonitor as deleteMonitorRequest,
  getMeSummary,
  listFavorites,
  listMonitorRuns,
  listMonitors,
  listWebhooks,
  updateMonitor,
} from "@/api/personal";
import type {
  FavoritePayload,
  FavoriteRead,
  MeSummaryRead,
  MonitorPayload,
  MonitorRead,
  MonitorRunRead,
  WebhookRead,
} from "@/api/personal";

const LAST_SEEN_KEY = "chatbi.me.lastSeenAt";

function favoriteKey(targetType: string, targetKey: string): string {
  return `${targetType}::${targetKey}`;
}

function monitorKey(datasourceId: string, code: string, subject: string): string {
  return `${datasourceId}::${code}::${subject}`;
}

function readLastSeen(): string | null {
  try {
    return localStorage.getItem(LAST_SEEN_KEY);
  } catch {
    return null;
  }
}

export const usePersonalStore = defineStore("personal", () => {
  const summary = ref<MeSummaryRead | null>(null);
  const favorites = ref<FavoriteRead[]>([]);
  const monitors = ref<MonitorRead[]>([]);
  const webhooks = ref<WebhookRead[]>([]);
  const loading = ref(false);
  const actionError = ref<string | null>(null);
  const lastSeenAt = ref<string | null>(readLastSeen());

  const favoriteKeys = computed(
    () => new Set(favorites.value.map((item) => favoriteKey(item.target_type, item.target_key))),
  );
  const monitorKeys = computed(
    () =>
      new Set(
        monitors.value.map((item) =>
          monitorKey(item.datasource_id, item.alert_code, item.alert_subject ?? ""),
        ),
      ),
  );
  /** 监控发生变化但用户还没看过，用于顶栏与个人中心红点。 */
  const hasUnreadChanges = computed(() => {
    const changedAt = summary.value?.last_change_at;
    if (changedAt === null || changedAt === undefined) return false;
    if (lastSeenAt.value === null) return true;
    return changedAt > lastSeenAt.value;
  });

  function isFavorite(targetType: string, targetKey: string): boolean {
    return favoriteKeys.value.has(favoriteKey(targetType, targetKey));
  }

  function findFavorite(targetType: string, targetKey: string): FavoriteRead | null {
    return (
      favorites.value.find(
        (item) =>
          item.target_type === targetType && item.target_key === targetKey,
      ) ?? null
    );
  }

  function isMonitored(datasourceId: string, code: string, subject: string): boolean {
    return monitorKeys.value.has(monitorKey(datasourceId, code, subject));
  }

  function markSeen(): void {
    const stamp = summary.value?.last_change_at;
    if (stamp === null || stamp === undefined) return;
    lastSeenAt.value = stamp;
    try {
      localStorage.setItem(LAST_SEEN_KEY, stamp);
    } catch {
      // 隐私模式下只保留内存状态。
    }
  }

  async function loadSummary(): Promise<void> {
    try {
      summary.value = await getMeSummary();
    } catch (caught) {
      actionError.value = caught instanceof Error ? caught.message : "个人数据读取失败";
    }
  }

  async function loadFavorites(): Promise<void> {
    try {
      favorites.value = (await listFavorites()).items;
    } catch (caught) {
      actionError.value = caught instanceof Error ? caught.message : "关注列表读取失败";
    }
  }

  async function loadMonitors(): Promise<void> {
    try {
      monitors.value = (await listMonitors()).items;
    } catch (caught) {
      actionError.value = caught instanceof Error ? caught.message : "监控列表读取失败";
    }
  }

  async function loadWebhooks(): Promise<void> {
    try {
      webhooks.value = (await listWebhooks()).items;
    } catch {
      // 非管理员没有 Webhook 权限，静默跳过即可。
      webhooks.value = [];
    }
  }

  async function loadAll(): Promise<void> {
    loading.value = true;
    actionError.value = null;
    try {
      await Promise.all([loadSummary(), loadFavorites(), loadMonitors(), loadWebhooks()]);
    } finally {
      loading.value = false;
    }
  }

  /** 关注/取消关注，返回操作后的状态。 */
  async function toggleFavorite(payload: FavoritePayload): Promise<boolean> {
    const existing = findFavorite(payload.target_type, payload.target_key);
    if (existing !== null) {
      await deleteFavoriteRequest(existing.id);
      favorites.value = favorites.value.filter((item) => item.id !== existing.id);
      await loadSummary();
      return false;
    }
    const created = await addFavoriteRequest(payload);
    favorites.value = [created, ...favorites.value];
    await loadSummary();
    return true;
  }

  async function removeFavorite(favoriteId: string): Promise<void> {
    await deleteFavoriteRequest(favoriteId);
    favorites.value = favorites.value.filter((item) => item.id !== favoriteId);
    await loadSummary();
  }

  async function addMonitor(payload: MonitorPayload): Promise<MonitorRead> {
    const created = await createMonitorRequest(payload);
    monitors.value = [created, ...monitors.value];
    await loadSummary();
    return created;
  }

  async function toggleMonitorState(monitorId: string): Promise<void> {
    const current = monitors.value.find((item) => item.id === monitorId);
    if (current === undefined) return;
    const updated = await updateMonitor(monitorId, {
      state: current.state === "active" ? "paused" : "active",
    });
    monitors.value = monitors.value.map((item) => (item.id === monitorId ? updated : item));
    await loadSummary();
  }

  async function removeMonitor(monitorId: string): Promise<void> {
    await deleteMonitorRequest(monitorId);
    monitors.value = monitors.value.filter((item) => item.id !== monitorId);
    await loadSummary();
  }

  async function runCheck(monitorId: string): Promise<MonitorRunRead> {
    const run = await checkMonitorRequest(monitorId);
    await Promise.all([loadMonitors(), loadSummary()]);
    return run;
  }

  async function loadRuns(monitorId: string): Promise<MonitorRunRead[]> {
    return (await listMonitorRuns(monitorId)).items;
  }

  return {
    summary,
    favorites,
    monitors,
    webhooks,
    loading,
    actionError,
    lastSeenAt,
    hasUnreadChanges,
    isFavorite,
    isMonitored,
    markSeen,
    loadSummary,
    loadFavorites,
    loadMonitors,
    loadWebhooks,
    loadAll,
    toggleFavorite,
    removeFavorite,
    addMonitor,
    toggleMonitorState,
    removeMonitor,
    runCheck,
    loadRuns,
  };
});
