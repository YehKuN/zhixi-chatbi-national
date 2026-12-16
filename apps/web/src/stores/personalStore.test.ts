import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";

import type { FavoriteRead, MonitorRead } from "@/api/personal";
import { usePersonalStore } from "./personalStore";

function favorite(overrides: Partial<FavoriteRead>): FavoriteRead {
  return {
    id: "fav_1",
    target_type: "alert",
    target_key: "ds_1::group_low::华东",
    title: "「华东」转化率偏低",
    subtitle: null,
    meta: null,
    created_at: "2026-12-15T00:00:00Z",
    ...overrides,
  };
}

function monitor(overrides: Partial<MonitorRead>): MonitorRead {
  return {
    id: "mon_1",
    datasource_id: "ds_1",
    datasource_name: "订单数据",
    alert_code: "group_low",
    alert_subject: "华东",
    title: "「华东」转化率偏低",
    threshold_pct: 10,
    schedule_spec: "daily:09:00",
    state: "active",
    last_status: "ok",
    last_value: 4.2,
    last_detail: null,
    last_checked_at: null,
    created_at: "2026-12-15T00:00:00Z",
    ...overrides,
  };
}

describe("personalStore", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("detects followed alerts and monitored items by stable keys", () => {
    const store = usePersonalStore();
    store.favorites = [favorite({})];
    store.monitors = [monitor({})];

    expect(store.isFavorite("alert", "ds_1::group_low::华东")).toBe(true);
    expect(store.isFavorite("alert", "ds_1::group_low::华南")).toBe(false);
    expect(store.isMonitored("ds_1", "group_low", "华东")).toBe(true);
    expect(store.isMonitored("ds_1", "group_low", "")).toBe(false);
  });

  it("flags unread changes until the summary is marked seen", () => {
    const store = usePersonalStore();
    store.summary = {
      favorites: { alert: 0, report: 0, session: 0 },
      monitors_active: 1,
      monitors_changed: 1,
      last_change_at: "2026-12-15T10:00:00Z",
    };
    expect(store.hasUnreadChanges).toBe(true);
    store.markSeen();
    expect(store.hasUnreadChanges).toBe(false);
    expect(store.lastSeenAt).toBe("2026-12-15T10:00:00Z");
  });
});
