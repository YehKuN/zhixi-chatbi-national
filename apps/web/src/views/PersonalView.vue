<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  BellRing,
  FileText,
  LoaderCircle,
  MessageSquareText,
  Pause,
  Play,
  RefreshCw,
  Radar,
  Star,
  Trash2,
  Webhook,
  X,
} from "@lucide/vue";

import { createWebhook, deleteWebhook, testWebhook } from "@/api/personal";
import type { FavoriteRead, MonitorRead, MonitorRunRead, WebhookRead } from "@/api/personal";
import { useAuthStore } from "@/stores/authStore";
import { usePersonalStore } from "@/stores/personalStore";

const auth = useAuthStore();
const personal = usePersonalStore();
const router = useRouter();

const busyMonitorId = ref<string | null>(null);
const historyMonitorId = ref<string | null>(null);
const history = ref<MonitorRunRead[]>([]);
const webhookName = ref("");
const webhookUrl = ref("");
const webhookBusy = ref(false);
const webhookFeedback = ref<string | null>(null);

const favoriteGroups = computed(() => [
  { type: "alert" as const, label: "预警", items: personal.favorites.filter((item) => item.target_type === "alert") },
  { type: "report" as const, label: "报告", items: personal.favorites.filter((item) => item.target_type === "report") },
  { type: "session" as const, label: "会话", items: personal.favorites.filter((item) => item.target_type === "session") },
]);

const recentAlerts = computed(() =>
  personal.monitors
    .filter((item) => item.last_status === "changed" || item.last_status === "resolved")
    .slice(0, 6),
);

const favoriteTotal = computed(
  () =>
    (personal.summary?.favorites.alert ?? 0) +
    (personal.summary?.favorites.report ?? 0) +
    (personal.summary?.favorites.session ?? 0),
);

function statusLabel(status: MonitorRead["last_status"]): string {
  if (status === "changed") return "已变化";
  if (status === "resolved") return "已解除";
  if (status === "failed") return "检查失败";
  if (status === "ok") return "正常";
  return "待检查";
}

function formatTime(value: string | null): string {
  if (value === null) return "尚未检查";
  return new Date(value).toLocaleString("zh-CN", { hour12: false });
}

function favoritePath(item: FavoriteRead): string {
  if (item.target_type === "report") return "/workspace?section=reports";
  if (item.target_type === "session") return "/ask";
  return "/workspace";
}

async function runCheck(monitor: MonitorRead): Promise<void> {
  busyMonitorId.value = monitor.id;
  try {
    await personal.runCheck(monitor.id);
    if (historyMonitorId.value === monitor.id) {
      history.value = await personal.loadRuns(monitor.id);
    }
  } finally {
    busyMonitorId.value = null;
  }
}

async function toggleState(monitor: MonitorRead): Promise<void> {
  busyMonitorId.value = monitor.id;
  try {
    await personal.toggleMonitorState(monitor.id);
  } finally {
    busyMonitorId.value = null;
  }
}

async function removeMonitor(monitor: MonitorRead): Promise<void> {
  busyMonitorId.value = monitor.id;
  try {
    await personal.removeMonitor(monitor.id);
    if (historyMonitorId.value === monitor.id) {
      historyMonitorId.value = null;
      history.value = [];
    }
  } finally {
    busyMonitorId.value = null;
  }
}

async function toggleHistory(monitor: MonitorRead): Promise<void> {
  if (historyMonitorId.value === monitor.id) {
    historyMonitorId.value = null;
    history.value = [];
    return;
  }
  historyMonitorId.value = monitor.id;
  history.value = await personal.loadRuns(monitor.id);
}

async function addWebhook(): Promise<void> {
  if (webhookName.value.trim() === "" || webhookUrl.value.trim() === "") return;
  webhookBusy.value = true;
  webhookFeedback.value = null;
  try {
    const created = await createWebhook({
      name: webhookName.value.trim(),
      url: webhookUrl.value.trim(),
    });
    personal.webhooks = [created, ...personal.webhooks];
    webhookName.value = "";
    webhookUrl.value = "";
    webhookFeedback.value = "已添加，可点「测试推送」验证可达性";
  } catch (caught) {
    webhookFeedback.value = caught instanceof Error ? caught.message : "添加失败";
  } finally {
    webhookBusy.value = false;
  }
}

async function sendTest(item: WebhookRead): Promise<void> {
  webhookBusy.value = true;
  webhookFeedback.value = null;
  try {
    const result = await testWebhook(item.id);
    webhookFeedback.value = result.ok
      ? `测试成功 · HTTP ${result.status_code} · ${result.elapsed_ms}ms`
      : `测试失败：${result.error ?? "未知错误"}`;
    await personal.loadWebhooks();
  } catch (caught) {
    webhookFeedback.value = caught instanceof Error ? caught.message : "测试失败";
  } finally {
    webhookBusy.value = false;
  }
}

async function removeWebhook(item: WebhookRead): Promise<void> {
  webhookBusy.value = true;
  try {
    await deleteWebhook(item.id);
    personal.webhooks = personal.webhooks.filter((row) => row.id !== item.id);
  } finally {
    webhookBusy.value = false;
  }
}

async function logout(): Promise<void> {
  await auth.logout();
  await router.replace("/login");
}

onMounted(async () => {
  await personal.loadAll();
  personal.markSeen();
});
</script>

<template>
  <section class="me-page">
    <header class="me-head">
      <div>
        <p class="me-eyebrow"><Star :size="14" />个人中心</p>
        <h1>{{ auth.user?.display_name ?? "未登录" }} 的关注与监控</h1>
        <p class="me-sub">{{ auth.enterprise?.name ?? "未绑定企业" }} · {{ auth.roleLabel }}</p>
      </div>
      <button class="me-refresh" type="button" :disabled="personal.loading" @click="personal.loadAll()">
        <LoaderCircle v-if="personal.loading" :size="15" class="me-spin" />
        <RefreshCw v-else :size="15" />刷新
      </button>
    </header>

    <p v-if="personal.actionError" class="me-alert">{{ personal.actionError }}</p>

    <div class="me-cards">
      <article class="me-card">
        <small>我的关注</small>
        <strong>{{ favoriteTotal }}</strong>
        <em>预警 / 报告 / 会话</em>
      </article>
      <article class="me-card">
        <small>监控中</small>
        <strong>{{ personal.summary?.monitors_active ?? 0 }}</strong>
        <em>按调度自动检查</em>
      </article>
      <article class="me-card">
        <small>待处理变化</small>
        <strong>{{ personal.summary?.monitors_changed ?? 0 }}</strong>
        <em>{{ personal.hasUnreadChanges ? "有新的变化提醒" : "暂无新提醒" }}</em>
      </article>
    </div>

    <section class="me-panel">
      <header class="me-panel-head"><h2>我的监控</h2><span>{{ personal.monitors.length }} 项</span></header>
      <div v-if="personal.monitors.length === 0" class="me-empty">
        <Radar :size="20" />
        <strong>还没有监控项</strong>
        <span>在驾驶舱的「数据预警」里点雷达图标，就能把一条预警变成定期检查。</span>
      </div>
      <ul v-else class="monitor-list">
        <li v-for="monitor in personal.monitors" :key="monitor.id" class="monitor-row">
          <div class="monitor-main">
            <span class="monitor-status" :class="'is-' + (monitor.last_status ?? 'idle')">{{ statusLabel(monitor.last_status) }}</span>
            <strong>{{ monitor.title }}</strong>
            <small>
              {{ monitor.datasource_name ?? monitor.datasource_id }} · 阈值 {{ monitor.threshold_pct }} ·
              {{ monitor.schedule_spec }} · {{ formatTime(monitor.last_checked_at) }}
            </small>
            <p v-if="monitor.last_detail" class="monitor-detail">{{ monitor.last_detail }}</p>
          </div>
          <div class="monitor-actions">
            <button type="button" :disabled="busyMonitorId === monitor.id" @click="runCheck(monitor)">
              <LoaderCircle v-if="busyMonitorId === monitor.id" :size="13" class="me-spin" />
              <RefreshCw v-else :size="13" />立即检查
            </button>
            <button type="button" :disabled="busyMonitorId === monitor.id" @click="toggleState(monitor)">
              <Play v-if="monitor.state === 'paused'" :size="13" /><Pause v-else :size="13" />
              {{ monitor.state === "paused" ? "恢复" : "暂停" }}
            </button>
            <button type="button" @click="toggleHistory(monitor)">
              <FileText :size="13" />{{ historyMonitorId === monitor.id ? "收起历史" : "历史" }}
            </button>
            <button type="button" class="is-danger" :disabled="busyMonitorId === monitor.id" @click="removeMonitor(monitor)">
              <Trash2 :size="13" />删除
            </button>
          </div>
          <div v-if="historyMonitorId === monitor.id" class="monitor-history">
            <p v-if="history.length === 0" class="me-empty-inline">还没有检查记录</p>
            <ul v-else>
              <li v-for="run in history" :key="run.id">
                <span class="monitor-status" :class="'is-' + run.status">{{ statusLabel(run.status) }}</span>
                <small>{{ formatTime(run.created_at) }}</small>
                <span>{{ run.summary }}</span>
              </li>
            </ul>
          </div>
        </li>
      </ul>
    </section>

    <section class="me-panel">
      <header class="me-panel-head"><h2>我的关注</h2><span>{{ personal.favorites.length }} 条</span></header>
      <div v-if="personal.favorites.length === 0" class="me-empty">
        <Star :size="20" />
        <strong>还没有关注内容</strong>
        <span>在驾驶舱预警、报告工作台或工作台会话上点星标即可收藏。</span>
      </div>
      <div v-else class="favorite-groups">
        <div v-for="group in favoriteGroups" :key="group.type" class="favorite-group">
          <h3>{{ group.label }}<span>{{ group.items.length }}</span></h3>
          <p v-if="group.items.length === 0" class="me-empty-inline">暂无</p>
          <ul v-else>
            <li v-for="item in group.items" :key="item.id">
              <button type="button" class="favorite-open" @click="router.push(favoritePath(item))">
                <MessageSquareText v-if="item.target_type === 'session'" :size="13" />
                <FileText v-else-if="item.target_type === 'report'" :size="13" />
                <BellRing v-else :size="13" />
                <span>{{ item.title }}</span>
                <small v-if="item.subtitle">{{ item.subtitle }}</small>
              </button>
              <button type="button" class="favorite-remove" title="取消关注" @click="personal.removeFavorite(item.id)">
                <X :size="13" />
              </button>
            </li>
          </ul>
        </div>
      </div>
    </section>

    <section class="me-panel">
      <header class="me-panel-head"><h2>最近提醒</h2><span>来自监控检查</span></header>
      <p v-if="recentAlerts.length === 0" class="me-empty-inline">暂时没有变化提醒</p>
      <ul v-else class="alert-log">
        <li v-for="monitor in recentAlerts" :key="monitor.id">
          <span class="monitor-status" :class="'is-' + (monitor.last_status ?? 'idle')">{{ statusLabel(monitor.last_status) }}</span>
          <strong>{{ monitor.title }}</strong>
          <small>{{ formatTime(monitor.last_checked_at) }}</small>
          <p>{{ monitor.last_detail }}</p>
        </li>
      </ul>
    </section>

    <section v-if="auth.isEnterpriseAdmin" class="me-panel">
      <header class="me-panel-head"><h2>Webhook 提醒</h2><span>仅企业管理员可配置</span></header>
      <div class="webhook-form">
        <input v-model="webhookName" type="text" placeholder="名称，例如「运营群机器人」" aria-label="Webhook 名称" />
        <input v-model="webhookUrl" type="text" placeholder="https://... 支持钉钉/飞书/企微机器人地址" aria-label="Webhook 地址" />
        <button type="button" :disabled="webhookBusy" @click="addWebhook">添加</button>
      </div>
      <p v-if="webhookFeedback" class="webhook-feedback">{{ webhookFeedback }}</p>
      <p v-if="personal.webhooks.length === 0" class="me-empty-inline">还没有配置 Webhook，监控变化只会记录在「最近提醒」里。</p>
      <ul v-else class="webhook-list">
        <li v-for="item in personal.webhooks" :key="item.id">
          <Webhook :size="14" />
          <span class="webhook-copy"><strong>{{ item.name }}</strong><small>{{ item.url_masked }}</small></span>
          <em :class="item.last_status === 'failed' ? 'is-bad' : 'is-ok'">{{ item.last_status ?? "未发送" }}</em>
          <button type="button" :disabled="webhookBusy" @click="sendTest(item)">测试推送</button>
          <button type="button" class="is-danger" :disabled="webhookBusy" @click="removeWebhook(item)">删除</button>
        </li>
      </ul>
    </section>

    <section class="me-panel">
      <header class="me-panel-head"><h2>账号</h2><span>{{ auth.user?.username ?? "-" }}</span></header>
      <dl class="account-grid">
        <div><dt>显示名称</dt><dd>{{ auth.user?.display_name ?? "-" }}</dd></div>
        <div><dt>角色</dt><dd>{{ auth.roleLabel }}{{ auth.canWrite ? "" : "（只读）" }}</dd></div>
        <div><dt>所属企业</dt><dd>{{ auth.enterprise?.name ?? "-" }}</dd></div>
        <div><dt>企业 ID</dt><dd>{{ auth.enterprise?.code ?? "-" }}</dd></div>
      </dl>
      <button type="button" class="account-logout" @click="logout">退出登录</button>
    </section>
  </section>
</template>

<style scoped>
.me-page {
  --me-ink: #e5effc;
  --me-ink-strong: #f0f7ff;
  --me-muted: #8598b3;
  --me-subtle: #60738e;
  --me-accent: #53d6ff;
  --me-accent-soft: #8de6ff;
  --me-accent-ink: #b7efff;
  --me-green: #35d6a5;
  --me-amber: #f2b566;
  --me-red: #ff8a94;
  --me-panel: linear-gradient(143deg, rgba(13, 28, 47, .92), rgba(9, 22, 39, .91));
  --me-card: linear-gradient(140deg, rgba(16, 35, 57, .88), rgba(11, 25, 43, .89));
  --me-surface: rgba(8, 22, 39, .62);
  --me-border: rgba(104, 157, 204, .16);
  --me-border-hi: rgba(101, 193, 238, .32);
  --me-hover: rgba(54, 108, 151, .16);
  --me-btn-bg: rgba(17, 38, 60, .5);
  --me-btn-border: rgba(107, 157, 195, .2);
  --me-btn-ink: #9bb1c9;
  --me-shadow: 0 10px 30px rgba(0, 7, 16, .16), inset 0 1px rgba(198, 226, 255, .022);
  --me-focus: 0 0 0 3px rgba(83, 214, 255, .14);
  display: grid;
  min-height: calc(100dvh - 48px);
  align-content: start;
  gap: 16px;
  padding: 28px max(24px, calc((100% - 1180px) / 2)) 44px;
  color: var(--me-ink);
  font-family: "Manrope", "Noto Sans SC", Inter, system-ui, sans-serif;
  background:
    radial-gradient(ellipse at 79% 10%, rgba(27, 73, 119, .2), transparent 32%),
    radial-gradient(ellipse at 33% 88%, rgba(44, 79, 139, .14), transparent 34%),
    linear-gradient(rgba(120, 169, 210, .022) 1px, transparent 1px),
    linear-gradient(90deg, rgba(120, 169, 210, .022) 1px, transparent 1px),
    linear-gradient(136deg, #07111f 0%, #081526 50%, #071221 100%);
  background-size: auto, auto, 54px 54px, 54px 54px, auto;
}
html[data-theme="light"] .me-page {
  --me-ink: #172454;
  --me-ink-strong: #172454;
  --me-muted: #5f6d92;
  --me-subtle: #8794b5;
  --me-accent: #2f7df6;
  --me-accent-soft: #2f55c7;
  --me-accent-ink: #2f55c7;
  --me-green: #2f9e7a;
  --me-amber: #b56f12;
  --me-red: #c43d46;
  --me-panel: rgba(255, 255, 255, .86);
  --me-card: rgba(255, 255, 255, .9);
  --me-surface: rgba(244, 247, 255, .9);
  --me-border: #dfe7f7;
  --me-border-hi: #c7d5f2;
  --me-hover: rgba(23, 36, 84, .05);
  --me-btn-bg: rgba(255, 255, 255, .8);
  --me-btn-border: #dfe7f7;
  --me-btn-ink: #5f6d92;
  --me-shadow: 0 10px 28px rgba(23, 36, 84, .06), inset 0 1px rgba(255, 255, 255, .7);
  --me-focus: 0 0 0 3px rgba(47, 125, 246, .14);
  background:
    radial-gradient(ellipse at 18% 12%, rgba(255, 255, 255, .95), transparent 46%),
    radial-gradient(ellipse at 82% 78%, rgba(214, 228, 255, .9), transparent 52%),
    linear-gradient(rgba(70, 110, 190, .045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(70, 110, 190, .045) 1px, transparent 1px),
    linear-gradient(128deg, #eaf5ff 0%, #eef2ff 44%, #f4f0ff 100%);
  background-size: auto, auto, 54px 54px, 54px 54px, auto;
}
.me-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; }
.me-eyebrow { display: inline-flex; align-items: center; gap: 6px; margin: 0 0 8px; color: var(--me-accent); font-size: 11.5px; letter-spacing: .04em; }
.me-head h1 { margin: 0; color: var(--me-ink-strong); font-size: clamp(21px, 2.1vw, 26px); font-weight: 650; letter-spacing: -.6px; }
.me-sub { margin: 7px 0 0; color: var(--me-muted); font-size: 12.5px; }
.me-refresh { display: inline-flex; align-items: center; gap: 6px; height: 32px; border: 1px solid var(--me-btn-border); border-radius: 8px; background: var(--me-btn-bg); padding: 0 12px; color: var(--me-btn-ink); font: inherit; font-size: 12.5px; cursor: pointer; transition: border-color .2s, color .2s, background .2s; }
.me-refresh:hover:not(:disabled) { border-color: var(--me-border-hi); color: var(--me-accent-ink); }
.me-refresh:focus-visible { outline: none; box-shadow: var(--me-focus); }
.me-alert { margin: 0; border: 1px solid color-mix(in srgb, var(--me-red) 42%, transparent); border-radius: 8px; background: color-mix(in srgb, var(--me-red) 10%, transparent); padding: 9px 12px; color: var(--me-red); font-size: 12.5px; }
.me-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 12px; }
.me-card { display: grid; gap: 4px; border: 1px solid var(--me-border); border-radius: 10px; background: var(--me-card); padding: 14px 16px 12px; box-shadow: var(--me-shadow); }
.me-card small { color: var(--me-muted); font-size: 11px; letter-spacing: .03em; }
.me-card strong { color: var(--me-ink-strong); font-size: 24px; font-weight: 650; letter-spacing: -.03em; }
.me-card em { color: var(--me-subtle); font-size: 10.5px; font-style: normal; }
.me-panel { display: grid; gap: 12px; border: 1px solid var(--me-border); border-radius: 10px; background: var(--me-panel); padding: 16px 18px; box-shadow: var(--me-shadow); }
.me-panel-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.me-panel-head h2 { margin: 0; color: var(--me-ink-strong); font-size: 14px; font-weight: 600; }
.me-panel-head span { color: var(--me-subtle); font-size: 11px; }
.me-empty { display: grid; justify-items: center; gap: 6px; padding: 26px 16px; color: var(--me-muted); text-align: center; }
.me-empty strong { color: var(--me-ink); font-size: 13px; }
.me-empty span { font-size: 12px; line-height: 1.6; }
.me-empty-inline { margin: 0; color: var(--me-muted); font-size: 12px; }
.monitor-list, .alert-log, .webhook-list, .favorite-group ul { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }
.monitor-row { display: grid; gap: 8px; border: 1px solid var(--me-border); border-radius: 9px; background: var(--me-surface); padding: 11px 12px; }
.monitor-main { display: grid; gap: 3px; }
.monitor-main strong { color: var(--me-ink-strong); font-size: 13.5px; }
.monitor-main small { color: var(--me-muted); font-size: 11.5px; }
.monitor-detail { margin: 2px 0 0; color: var(--me-muted); font-size: 12px; line-height: 1.55; }
.monitor-status { display: inline-flex; width: fit-content; align-items: center; border-radius: 999px; padding: 1px 8px; font-size: 10.5px; }
.monitor-status.is-ok { background: color-mix(in srgb, var(--me-green) 16%, transparent); color: var(--me-green); }
.monitor-status.is-changed { background: color-mix(in srgb, var(--me-amber) 18%, transparent); color: var(--me-amber); }
.monitor-status.is-resolved { background: color-mix(in srgb, var(--me-accent) 14%, transparent); color: var(--me-accent); }
.monitor-status.is-failed { background: color-mix(in srgb, var(--me-red) 14%, transparent); color: var(--me-red); }
.monitor-status.is-idle { background: color-mix(in srgb, var(--me-muted) 14%, transparent); color: var(--me-muted); }
.monitor-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.monitor-actions button, .webhook-list button { display: inline-flex; align-items: center; gap: 4px; height: 26px; border: 1px solid var(--me-btn-border); border-radius: 7px; background: var(--me-btn-bg); padding: 0 9px; color: var(--me-btn-ink); font: inherit; font-size: 11.5px; cursor: pointer; transition: border-color .2s, color .2s; }
.monitor-actions button:hover:not(:disabled), .webhook-list button:hover:not(:disabled) { border-color: var(--me-border-hi); color: var(--me-accent-ink); }
.monitor-actions button:disabled, .webhook-list button:disabled { opacity: .55; cursor: default; }
.monitor-actions button.is-danger:hover:not(:disabled), .webhook-list button.is-danger:hover:not(:disabled) { border-color: color-mix(in srgb, var(--me-red) 50%, transparent); color: var(--me-red); }
.monitor-history { border-top: 1px dashed var(--me-border); padding-top: 8px; }
.monitor-history ul { margin: 0; padding: 0; list-style: none; display: grid; gap: 6px; }
.monitor-history li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; color: var(--me-muted); font-size: 11.5px; }
.favorite-groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; }
.favorite-group h3 { display: flex; align-items: center; gap: 6px; margin: 0 0 7px; color: var(--me-ink-strong); font-size: 12.5px; }
.favorite-group h3 span { color: var(--me-subtle); font-size: 11px; font-weight: 400; }
.favorite-group li { display: flex; align-items: center; gap: 6px; }
.favorite-open { display: flex; min-width: 0; flex: 1; align-items: center; gap: 6px; border: 0; background: transparent; padding: 4px 0; color: var(--me-ink); font: inherit; font-size: 12.5px; text-align: left; cursor: pointer; }
.favorite-open:hover { color: var(--me-accent-ink); }
.favorite-open span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.favorite-open small { color: var(--me-muted); font-size: 11px; }
.favorite-remove { border: 0; background: transparent; color: var(--me-subtle); cursor: pointer; }
.favorite-remove:hover { color: var(--me-red); }
.alert-log li { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 8px; border-bottom: 1px dashed var(--me-border); padding-bottom: 8px; }
.alert-log li strong { color: var(--me-ink); font-size: 12.5px; }
.alert-log li p { grid-column: 1 / -1; margin: 0; color: var(--me-muted); font-size: 12px; }
.alert-log li small { color: var(--me-subtle); font-size: 11px; }
.webhook-form { display: grid; grid-template-columns: 200px minmax(0, 1fr) auto; gap: 8px; }
.webhook-form input { border: 1px solid var(--me-border); border-radius: 8px; background: var(--me-surface); padding: 8px 11px; color: var(--me-ink); font: inherit; font-size: 12.5px; transition: border-color .2s, box-shadow .2s; }
.webhook-form input::placeholder { color: var(--me-subtle); }
.webhook-form input:focus { border-color: var(--me-border-hi); outline: none; box-shadow: var(--me-focus); }
.webhook-form button { height: 34px; border: 1px solid rgba(86, 208, 245, .32); border-radius: 8px; background: linear-gradient(120deg, rgba(27, 158, 198, .22), rgba(77, 103, 205, .22)); padding: 0 14px; color: #a6eaff; font: inherit; font-size: 12.5px; font-weight: 600; cursor: pointer; transition: border-color .2s, filter .2s; }
.webhook-form button:hover:not(:disabled) { border-color: rgba(108, 214, 245, .5); filter: brightness(1.12); }
html[data-theme="light"] .webhook-form button { border-color: rgba(47, 125, 246, .32); background: linear-gradient(120deg, rgba(47, 125, 246, .12), rgba(91, 107, 239, .14)); color: #2f55c7; }
.webhook-feedback { margin: 0; color: var(--me-muted); font-size: 12px; }
.webhook-list li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; border: 1px solid var(--me-border); border-radius: 9px; background: var(--me-surface); padding: 9px 11px; color: var(--me-muted); }
.webhook-copy { display: grid; min-width: 0; flex: 1; }
.webhook-copy strong { color: var(--me-ink-strong); font-size: 12.5px; }
.webhook-copy small { color: var(--me-muted); font-size: 11px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.webhook-list em { font-size: 11px; font-style: normal; }
.webhook-list em.is-ok { color: var(--me-green); }
.webhook-list em.is-bad { color: var(--me-red); }
.account-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; margin: 0; }
.account-grid dt { color: var(--me-subtle); font-size: 11.5px; }
.account-grid dd { margin: 3px 0 0; color: var(--me-ink); font-size: 13px; }
.account-logout { display: inline-flex; align-items: center; justify-self: start; height: 32px; border: 1px solid var(--me-btn-border); border-radius: 8px; background: transparent; padding: 0 12px; color: var(--me-muted); font: inherit; font-size: 12.5px; cursor: pointer; transition: border-color .2s, color .2s; }
.account-logout:hover { border-color: color-mix(in srgb, var(--me-red) 46%, transparent); color: var(--me-red); }
.me-spin { animation: me-spin 1s linear infinite; }
@keyframes me-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .me-spin { animation: none; } }
@media (max-width: 720px) { .webhook-form { grid-template-columns: minmax(0, 1fr); } }
</style>
