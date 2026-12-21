<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import {
  BellRing,
  Clock3,
  Play,
  Plus,
  RefreshCw,
  Send,
  Trash2,
  Webhook,
} from "@lucide/vue";

import {
  createSchedule,
  deleteSchedule,
  listScheduleRuns,
  listSchedules,
  runScheduleNow,
  updateSchedule,
} from "@/api/governance";
import type { ScheduledJob, ScheduleRun } from "@/api/governance";
import { ApiClientError } from "@/api/client";
import {
  createWebhook,
  deleteWebhook,
  listWebhooks,
  testWebhook,
  updateWebhook,
} from "@/api/personal";
import type { WebhookRead } from "@/api/personal";
import { formatDateTimeText } from "@/lib/insightFormat";
import { useAuthStore } from "@/stores/authStore";
import { useDatasourceStore } from "@/stores/datasourceStore";

const auth = useAuthStore();
const datasources = useDatasourceStore();

const isAdmin = computed(() => auth.isEnterpriseAdmin);
const canManage = computed(() => auth.canWrite);

const webhooks = ref<WebhookRead[]>([]);
const jobs = ref<ScheduledJob[]>([]);
const loading = ref(false);
const busy = ref(false);
const error = ref<string | null>(null);
const feedback = ref<string | null>(null);
const webhookForm = reactive({ name: "", url: "" });
const jobForm = reactive({
  kind: "weekly_report" as "weekly_report" | "anomaly_scan",
  datasourceId: "",
  spec: "weekly:1:09:00",
  pushWebhook: true,
});
const latestRun = ref<ScheduleRun | null>(null);
const latestRunLabel = ref("");
const historyJobId = ref<string | null>(null);
const historyRuns = ref<ScheduleRun[]>([]);

function describeError(caught: unknown): string {
  if (caught instanceof ApiClientError) {
    const messages: Record<string, string> = {
      ROLE_FORBIDDEN: "当前角色无权执行该操作",
      AUTH_REQUIRED: "登录状态已失效，请重新登录",
      WEBHOOK_URL_INVALID: "Webhook 地址不合法（需 http/https，生产环境不允许内网地址）",
      SCHEDULE_SPEC_INVALID: "时间表达式需为 every:<分钟>、daily:<HH:MM> 或 weekly:<1-7>:<HH:MM>",
      VALIDATION_ERROR: "提交内容不合法，请检查后重试",
    };
    return messages[caught.code] ?? caught.message;
  }
  return caught instanceof Error ? caught.message : "请求失败，请稍后重试";
}

function kindLabel(kind: ScheduledJob["kind"]): string {
  return kind === "weekly_report" ? "自动周报" : "异常扫描";
}

function datasourceName(id: string | null): string {
  if (!id) return "自动选择数据源";
  return datasources.items.find((item) => item.id === id)?.name ?? id;
}

function pushEnabled(job: ScheduledJob): boolean {
  return job.config?.push_webhook === true;
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    const [hooks, schedules] = await Promise.all([listWebhooks(), listSchedules()]);
    webhooks.value = hooks.items;
    jobs.value = schedules.items;
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    loading.value = false;
  }
  void datasources.load();
}

onMounted(() => {
  void load();
});

async function addWebhook(): Promise<void> {
  const name = webhookForm.name.trim();
  const url = webhookForm.url.trim();
  if (name === "" || url === "") {
    feedback.value = "请填写通道名称与 Webhook 地址";
    return;
  }
  busy.value = true;
  feedback.value = null;
  error.value = null;
  try {
    const created = await createWebhook({ name, url });
    webhooks.value = [created, ...webhooks.value];
    webhookForm.name = "";
    webhookForm.url = "";
    feedback.value = "推送通道已添加，可点「测试推送」验证可达性";
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function toggleWebhook(item: WebhookRead): Promise<void> {
  busy.value = true;
  try {
    const updated = await updateWebhook(item.id, { enabled: !item.enabled });
    webhooks.value = webhooks.value.map((row) => (row.id === item.id ? updated : row));
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function sendTest(item: WebhookRead): Promise<void> {
  busy.value = true;
  feedback.value = null;
  error.value = null;
  try {
    const result = await testWebhook(item.id);
    feedback.value = result.ok
      ? `测试成功 · HTTP ${result.status_code} · ${result.elapsed_ms}ms`
      : `测试失败：${result.error ?? "未知错误"}`;
    webhooks.value = (await listWebhooks()).items;
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function removeWebhook(item: WebhookRead): Promise<void> {
  busy.value = true;
  try {
    await deleteWebhook(item.id);
    webhooks.value = webhooks.value.filter((row) => row.id !== item.id);
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function addJob(): Promise<void> {
  const spec = jobForm.spec.trim();
  if (spec === "") {
    feedback.value = "请填写执行计划，例如 weekly:1:09:00";
    return;
  }
  busy.value = true;
  feedback.value = null;
  error.value = null;
  try {
    const created = await createSchedule({
      kind: jobForm.kind,
      datasource_id: jobForm.datasourceId || null,
      schedule_spec: spec,
      config: jobForm.pushWebhook ? { push_webhook: true } : {},
    });
    jobs.value = [created, ...jobs.value];
    feedback.value = pushEnabled(created)
      ? "订阅已创建，到期后会执行并推送到已启用的 Webhook"
      : "订阅已创建，仅记录运行结果，不推送 Webhook";
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function toggleJob(item: ScheduledJob): Promise<void> {
  busy.value = true;
  try {
    const updated = await updateSchedule(item.id, { enabled: !item.enabled });
    jobs.value = jobs.value.map((row) => (row.id === item.id ? updated : row));
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function toggleJobPush(item: ScheduledJob): Promise<void> {
  busy.value = true;
  try {
    const updated = await updateSchedule(item.id, {
      config: { ...item.config, push_webhook: !pushEnabled(item) },
    });
    jobs.value = jobs.value.map((row) => (row.id === item.id ? updated : row));
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function runJob(item: ScheduledJob): Promise<void> {
  busy.value = true;
  feedback.value = null;
  error.value = null;
  try {
    const run = await runScheduleNow(item.id);
    latestRun.value = run;
    latestRunLabel.value = `${kindLabel(item.kind)} · ${datasourceName(item.datasource_id)}`;
    historyJobId.value = null;
    jobs.value = (await listSchedules()).items;
    feedback.value = run.status === "succeeded" ? "订阅任务已执行完成" : "订阅任务已执行，但结果失败";
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function removeJob(item: ScheduledJob): Promise<void> {
  busy.value = true;
  try {
    await deleteSchedule(item.id);
    jobs.value = jobs.value.filter((row) => row.id !== item.id);
    if (historyJobId.value === item.id) {
      historyJobId.value = null;
      historyRuns.value = [];
    }
  } catch (caught) {
    error.value = describeError(caught);
  } finally {
    busy.value = false;
  }
}

async function toggleHistory(item: ScheduledJob): Promise<void> {
  if (historyJobId.value === item.id) {
    historyJobId.value = null;
    historyRuns.value = [];
    return;
  }
  historyJobId.value = item.id;
  try {
    historyRuns.value = (await listScheduleRuns(item.id)).items;
  } catch (caught) {
    historyRuns.value = [];
    error.value = describeError(caught);
  }
}

function openHistoryRun(job: ScheduledJob, run: ScheduleRun): void {
  latestRun.value = run;
  latestRunLabel.value = `${kindLabel(job.kind)} · ${datasourceName(job.datasource_id)}`;
}
</script>

<template>
  <section class="module-stack sub-panel">
    <header class="page-heading module-heading">
      <div>
        <div class="eyebrow"><i />SUBSCRIPTIONS</div>
        <h1>订阅推送 <span>让周报和异常主动送上门。</span></h1>
        <p>按计划自动执行自动周报或异常扫描，并把结果推送到钉钉、飞书、企业微信等机器人 Webhook。</p>
      </div>
      <div class="heading-actions">
        <button type="button" class="outline-action interactive" :disabled="loading" @click="load">
          <RefreshCw :size="14" />刷新
        </button>
      </div>
    </header>

    <p v-if="error" class="module-error">{{ error }}</p>
    <p v-if="feedback" class="module-hint sub-feedback">{{ feedback }}</p>

    <section class="panel module-panel">
      <header class="panel-heading">
        <div>
          <div class="panel-kicker"><Webhook :size="13" />CHANNELS</div>
          <h2>推送通道</h2>
        </div>
        <span class="module-chip">
          {{ webhooks.length }} 个通道 · {{ webhooks.filter((item) => item.enabled).length }} 个已启用
        </span>
      </header>

      <div v-if="!isAdmin" class="module-hint">推送通道由企业管理员维护；你可以查看当前已配置的通道并在下方创建订阅。</div>
      <div v-else class="sub-webhook-form">
        <label class="module-field">
          <span>通道名称</span>
          <input v-model="webhookForm.name" type="text" placeholder="例如：运营群机器人" :disabled="busy" />
        </label>
        <label class="module-field">
          <span>Webhook 地址</span>
          <input v-model="webhookForm.url" type="text" placeholder="https://... 钉钉 / 飞书 / 企微机器人地址" :disabled="busy" />
        </label>
        <button type="button" class="primary-action interactive" :disabled="busy" @click="addWebhook">
          <Plus :size="14" />添加通道
        </button>
      </div>

      <div v-if="webhooks.length === 0" class="data-empty sub-empty">
        <Webhook :size="20" />
        <strong>还没有配置推送通道</strong>
        <span>企业管理员添加机器人 Webhook 后，订阅任务执行完成即可自动推送结果。</span>
      </div>
      <ul v-else class="module-list">
        <li v-for="item in webhooks" :key="item.id" class="module-item sub-item">
          <div class="module-item-head">
            <Webhook :size="14" />
            <strong>{{ item.name }}</strong>
            <span class="pill" :class="item.enabled ? 'is-good' : 'is-warn'">{{ item.enabled ? "已启用" : "已停用" }}</span>
            <span
              v-if="item.last_status"
              class="pill"
              :class="item.last_status === 'ok' ? 'is-good' : 'is-bad'"
            >最近推送 {{ item.last_status === "ok" ? "成功" : "失败" }}</span>
            <small>{{ item.url_masked }}</small>
          </div>
          <small class="module-hint">最近发送：{{ formatDateTimeText(item.last_sent_at) }}<template v-if="item.last_error"> · {{ item.last_error }}</template></small>
          <div v-if="isAdmin" class="module-actions">
            <button type="button" class="outline-action interactive" :disabled="busy" @click="sendTest(item)">
              <Send :size="13" />测试推送
            </button>
            <button type="button" class="outline-action interactive" :disabled="busy" @click="toggleWebhook(item)">
              {{ item.enabled ? "停用" : "启用" }}
            </button>
            <button type="button" class="outline-action interactive is-danger" :disabled="busy" @click="removeWebhook(item)">
              <Trash2 :size="13" />删除
            </button>
          </div>
        </li>
      </ul>
    </section>

    <section class="panel module-panel">
      <header class="panel-heading">
        <div>
          <div class="panel-kicker"><BellRing :size="13" />SCHEDULED JOBS</div>
          <h2>订阅任务</h2>
        </div>
        <span class="module-chip">{{ jobs.length }} 个订阅</span>
      </header>

      <div v-if="!canManage" class="module-hint">查看者只读：可以查看订阅与运行结果，不能新建或修改。</div>
      <template v-else>
        <div class="module-form sub-job-form">
          <label class="module-field">
            <span>推送内容</span>
            <select v-model="jobForm.kind" :disabled="busy">
              <option value="weekly_report">自动周报（含本周异常）</option>
              <option value="anomaly_scan">异常扫描</option>
            </select>
          </label>
          <label class="module-field">
            <span>数据源</span>
            <select v-model="jobForm.datasourceId" :disabled="busy">
              <option value="">自动选择就绪数据源</option>
              <option v-for="item in datasources.items" :key="item.id" :value="item.id">{{ item.name }}</option>
            </select>
          </label>
          <label class="module-field">
            <span>执行计划</span>
            <input v-model="jobForm.spec" type="text" placeholder="weekly:1:09:00" :disabled="busy" />
          </label>
          <button type="button" class="primary-action interactive" :disabled="busy" @click="addJob">
            <Plus :size="14" />新建订阅
          </button>
        </div>
        <label class="sub-check">
          <input v-model="jobForm.pushWebhook" type="checkbox" :disabled="busy" />
          任务完成后推送到已启用的 Webhook
        </label>
        <p class="module-hint">
          计划写法：every:&lt;分钟&gt;（例如 every:60）、daily:HH:MM（每天）、weekly:1-7:HH:MM（周一到周日，例如 weekly:1:09:00 表示每周一 09:00，按北京时间）。
        </p>
      </template>

      <div v-if="jobs.length === 0" class="data-empty sub-empty">
        <Clock3 :size="20" />
        <strong>还没有订阅任务</strong>
        <span>创建一个自动周报或异常扫描订阅，到期后自动执行并推送结果。</span>
      </div>
      <ul v-else class="module-list">
        <li v-for="item in jobs" :key="item.id" class="module-item">
          <div class="module-item-head">
            <span class="pill is-info">{{ kindLabel(item.kind) }}</span>
            <strong>{{ datasourceName(item.datasource_id) }}</strong>
            <span class="module-chip">{{ item.schedule_spec }}</span>
            <span class="pill" :class="pushEnabled(item) ? 'is-good' : ''">{{ pushEnabled(item) ? "推送 Webhook" : "仅记录" }}</span>
            <span class="pill" :class="item.enabled ? 'is-good' : 'is-warn'">{{ item.enabled ? "运行中" : "已暂停" }}</span>
          </div>
          <div class="sub-meta">
            <span>下次执行：{{ formatDateTimeText(item.next_run_at) }}</span>
            <span>上次执行：{{ formatDateTimeText(item.last_run_at) }}</span>
          </div>
          <div class="module-actions">
            <button v-if="canManage" type="button" class="outline-action interactive" :disabled="busy" @click="runJob(item)">
              <Play :size="13" />立即执行
            </button>
            <button v-if="canManage" type="button" class="outline-action interactive" :disabled="busy" @click="toggleJob(item)">
              {{ item.enabled ? "暂停" : "启用" }}
            </button>
            <button v-if="canManage" type="button" class="outline-action interactive" :disabled="busy" @click="toggleJobPush(item)">
              {{ pushEnabled(item) ? "关闭推送" : "开启推送" }}
            </button>
            <button type="button" class="outline-action interactive" @click="toggleHistory(item)">
              {{ historyJobId === item.id ? "收起历史" : "运行历史" }}
            </button>
            <button v-if="canManage" type="button" class="outline-action interactive is-danger" :disabled="busy" @click="removeJob(item)">
              <Trash2 :size="13" />删除
            </button>
          </div>
          <div v-if="historyJobId === item.id" class="sub-history">
            <p v-if="historyRuns.length === 0" class="module-hint">还没有运行记录</p>
            <button
              v-for="run in historyRuns"
              :key="run.id"
              type="button"
              class="sub-history-row"
              @click="openHistoryRun(item, run)"
            >
              <span class="pill" :class="run.status === 'succeeded' ? 'is-good' : 'is-bad'">
                {{ run.status === "succeeded" ? "成功" : "失败" }}
              </span>
              <span>{{ formatDateTimeText(run.finished_at ?? run.started_at) }}</span>
              <small>查看结果 →</small>
            </button>
          </div>
        </li>
      </ul>
    </section>

    <section v-if="latestRun" class="panel module-panel">
      <header class="panel-heading">
        <div>
          <div class="panel-kicker">LATEST RUN</div>
          <h2>最近一次执行结果</h2>
        </div>
        <div class="sub-run-chips">
          <span class="module-chip">{{ latestRunLabel }}</span>
          <span class="pill" :class="latestRun.status === 'succeeded' ? 'is-good' : 'is-bad'">
            {{ latestRun.status === "succeeded" ? "成功" : "失败" }}
          </span>
          <span class="module-chip">{{ formatDateTimeText(latestRun.finished_at ?? latestRun.started_at) }}</span>
        </div>
      </header>
      <p v-if="latestRun.error_message" class="module-error">{{ latestRun.error_message }}</p>
      <pre class="module-pre">{{ latestRun.markdown || "本次运行没有生成内容" }}</pre>
      <p v-if="latestRun.status === 'succeeded'" class="module-hint">
        订阅开启「推送 Webhook」时，相同内容会发送到所有已启用的 Webhook 通道。
      </p>
    </section>
  </section>
</template>

<style scoped>
.sub-feedback { color: var(--cb-green); }
.sub-webhook-form { display: grid; grid-template-columns: minmax(150px, 220px) minmax(0, 1fr) auto; gap: 10px; align-items: end; }
.sub-webhook-form .primary-action { height: 34px; }
.sub-job-form { grid-template-columns: minmax(170px, 1.1fr) minmax(170px, 1.1fr) minmax(150px, 1fr) auto; }
.sub-job-form .primary-action { height: 34px; }
.sub-check { display: inline-flex; align-items: center; gap: 7px; color: var(--cb-muted); font-size: 11.5px; cursor: pointer; }
.sub-check input { accent-color: var(--cb-cyan); }
.sub-item { gap: 6px; }
.sub-empty { min-height: 110px; }
.sub-meta { display: flex; flex-wrap: wrap; gap: 14px; color: var(--cb-subtle); font-size: 10.5px; }
.sub-history { display: grid; gap: 4px; border-top: 1px dashed var(--cb-border); padding-top: 8px; }
.sub-history-row { display: flex; align-items: center; gap: 10px; border: 0; border-radius: 6px; background: transparent; padding: 5px 6px; color: var(--cb-muted); font: inherit; font-size: 11px; text-align: left; cursor: pointer; }
.sub-history-row:hover { background: color-mix(in srgb, var(--cb-border) 45%, transparent); color: var(--cb-text); }
.sub-history-row small { margin-left: auto; color: var(--cb-subtle); font-size: 10px; }
.sub-run-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.outline-action.is-danger:hover:not(:disabled) { border-color: color-mix(in srgb, var(--cb-red) 50%, transparent); color: var(--cb-red); }
@media (max-width: 900px) {
  .sub-webhook-form, .sub-job-form { grid-template-columns: minmax(0, 1fr); }
}
</style>
