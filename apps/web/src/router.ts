import { createRouter, createWebHistory } from "vue-router";

import { readAuthToken } from "@/lib/authStorage";

const protectedMeta = { requiresAuth: true };

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: "/login", component: () => import("@/views/AuthView.vue"), meta: { public: true } },
    { path: "/admin", component: () => import("@/views/AdminConsole.vue"), meta: { public: true } },
    {
      path: "/share/reports/:token",
      component: () => import("@/views/SharedReportView.vue"),
      meta: { public: true },
    },
    {
      path: "/",
      redirect: () => (readAuthToken() ? "/workspace" : "/login"),
    },
    {
      path: "/workspace",
      component: () => import("@/views/ChatBIDashboard.vue"),
      meta: protectedMeta,
    },
    {
      path: "/ask",
      component: () => import("@/views/AskStudioView.vue"),
      meta: protectedMeta,
    },
    {
      path: "/analysis",
      component: () => import("@/views/WorkspaceView.vue"),
      meta: protectedMeta,
    },
    {
      path: "/datasources",
      component: () => import("@/views/DatasourcesView.vue"),
      meta: protectedMeta,
    },
    {
      path: "/settings/model",
      component: () => import("@/views/ModelSettingsView.vue"),
      meta: protectedMeta,
    },
    {
      path: "/enterprise",
      component: () => import("@/views/EnterpriseView.vue"),
      meta: protectedMeta,
    },
    {
      path: "/me",
      component: () => import("@/views/PersonalView.vue"),
      meta: protectedMeta,
    },
    {
      path: "/help",
      component: () => import("@/views/HelpView.vue"),
      meta: protectedMeta,
    },
  ],
});

router.beforeEach((to) => {
  const token = readAuthToken();
  if (to.path === "/login") {
    return token ? { path: "/workspace" } : true;
  }
  if (to.matched.some((record) => record.meta.requiresAuth) && !token) {
    return { path: "/login", query: { redirect: to.fullPath } };
  }
  return true;
});

const CHUNK_RELOAD_KEY = "chatbi.chunk-reload-at";
const CHUNK_RELOAD_COOLDOWN_MS = 10_000;

function safeSessionStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

/** 只有懒加载 chunk 拉取失败才值得整页刷新；其它错误交给调用方处理。 */
export function isChunkLoadFailure(message: string): boolean {
  return /dynamically imported module|Importing a module script failed|ChunkLoadError/i.test(
    message,
  );
}

/**
 * 发布后旧页面仍引用已删除的懒加载 chunk 时，动态 import 会 404。
 * 这里做一次性整页刷新，让浏览器重新获取最新 index.html 与 chunk；
 * 冷却窗口避免 chunk 真缺失时无限刷新。
 */
export function reloadOnceForChunkFailure(now: number = Date.now()): boolean {
  const storage = safeSessionStorage();
  const lastReload = Number(storage?.getItem(CHUNK_RELOAD_KEY) ?? "0");
  if (now - lastReload < CHUNK_RELOAD_COOLDOWN_MS) {
    return false;
  }
  storage?.setItem(CHUNK_RELOAD_KEY, String(now));
  window.location.reload();
  return true;
}

router.onError((error) => {
  const message = error instanceof Error ? error.message : String(error);
  if (isChunkLoadFailure(message)) {
    reloadOnceForChunkFailure();
  }
});

router.afterEach(() => {
  try {
    safeSessionStorage()?.removeItem(CHUNK_RELOAD_KEY);
  } catch {
    // 隐私模式下 storage 不可写时不影响导航。
  }
});
