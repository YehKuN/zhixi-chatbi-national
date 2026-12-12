<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { RouterLink, RouterView, useRouter } from "vue-router";
import {
  Activity,
  BarChart3,
  Database,
  FileText,
  LayoutDashboard,
  LogOut,
  Moon,
  Settings2,
  ShieldCheck,
  Sun,
} from "@lucide/vue";
import { getHealth, type HealthResponse } from "@/api/client";
import { useTheme } from "@/lib/theme";
import { useAuthStore } from "@/stores/authStore";

const router = useRouter();
const auth = useAuthStore();
const health = ref<HealthResponse | null>(null);
const { isDark, toggleTheme } = useTheme();
const healthLabel = computed(() => health.value?.status ?? "演示模式");
const profileName = computed(() => auth.user?.display_name ?? "未登录");
const profileDetail = computed(() =>
  auth.enterprise
    ? `${auth.enterprise.name} · ${auth.roleLabel}${auth.canWrite ? "" : " · 只读"}`
    : "尚未绑定企业",
);

onMounted(async () => {
  const onAdminConsole = router.currentRoute.value.path.startsWith("/admin");
  if (!onAdminConsole) {
    const hadToken = auth.isAuthenticated;
    await auth.refresh();
    if (hadToken && !auth.isAuthenticated) {
      await router.replace({
        path: "/login",
        query: { redirect: router.currentRoute.value.fullPath },
      });
    }
  }
  try {
    health.value = await getHealth();
  } catch {
    health.value = null;
  }
});

async function handleLogout(): Promise<void> {
  await auth.logout();
  await router.replace("/login");
}
</script>

<template>
  <div class="app-shell" :class="{ 'app-shell-light': !isDark }">
    <header class="app-topbar">
      <RouterLink class="app-brand" to="/workspace" aria-label="智析 ChatBI 工作台">
        <img class="app-brand-mark chatbi-brand-logo" src="/chatbi-mark.svg" alt="" aria-hidden="true" />
        <span class="app-brand-copy"><strong>智析 ChatBI</strong><small>企业数据智能中枢</small></span>
      </RouterLink>
      <nav class="app-nav" aria-label="主导航">
        <RouterLink to="/workspace"><LayoutDashboard :size="15" />工作台</RouterLink>
        <RouterLink to="/datasources"><Database :size="15" />数据资产</RouterLink>
        <RouterLink to="/settings/model"><Settings2 :size="15" />模型设置</RouterLink>
        <RouterLink to="/enterprise"><ShieldCheck :size="15" />企业治理</RouterLink>
      </nav>
      <div class="app-topbar-end">
        <div class="topbar-date">2026 / 10 / 29 · 周四</div>
        <div class="system-chip"><span class="status-dot" /><span>{{ health ? '系统在线' : '演示模式' }}</span><small>{{ healthLabel }}</small></div>
        <button class="icon-button" type="button" :aria-label="isDark ? '切换日间模式' : '切换夜间模式'" :title="isDark ? '切换日间模式' : '切换夜间模式'" @click="toggleTheme"><Sun v-if="isDark" :size="16" /><Moon v-else :size="16" /></button>
        <div class="profile-chip">
          <span class="profile-avatar">{{ auth.avatarText }}</span>
          <span class="profile-copy"><strong>{{ profileName }}</strong><small>{{ profileDetail }}</small></span>
          <button class="profile-logout" type="button" aria-label="退出登录" title="退出登录" @click="handleLogout"><LogOut :size="14" /></button>
        </div>
      </div>
    </header>
    <main class="app-content"><RouterView /></main>
  </div>
</template>
