import { beforeEach, describe, expect, it, vi } from "vitest";

import { isChunkLoadFailure, reloadOnceForChunkFailure } from "./router";

const RELOAD_KEY = "chatbi.chunk-reload-at";

describe("路由 chunk 加载失败兜底", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("只把动态 import 失败识别为 chunk 故障", () => {
    expect(
      isChunkLoadFailure(
        "Failed to fetch dynamically imported module: /assets/AdminConsole-UCYovIX4.js",
      ),
    ).toBe(true);
    expect(isChunkLoadFailure("Importing a module script failed.")).toBe(true);
    expect(isChunkLoadFailure("ChunkLoadError: Loading chunk 12 failed")).toBe(true);
    expect(isChunkLoadFailure("Network Error")).toBe(false);
  });

  it("冷却窗口内只刷新一次，避免无限重载", () => {
    const reload = vi.fn();
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      configurable: true,
      value: { ...originalLocation, reload },
    });
    try {
      const base = 1_700_000_000_000;
      expect(reloadOnceForChunkFailure(base)).toBe(true);
      expect(reload).toHaveBeenCalledTimes(1);
      expect(window.sessionStorage.getItem(RELOAD_KEY)).toBe(String(base));

      expect(reloadOnceForChunkFailure(base + 5_000)).toBe(false);
      expect(reload).toHaveBeenCalledTimes(1);

      expect(reloadOnceForChunkFailure(base + 12_000)).toBe(true);
      expect(reload).toHaveBeenCalledTimes(2);
    } finally {
      Object.defineProperty(window, "location", {
        configurable: true,
        value: originalLocation,
      });
    }
  });
});
