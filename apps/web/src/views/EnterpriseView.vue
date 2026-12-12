<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import {
  Download,
  Gauge,
  KeyRound,
  LoaderCircle,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Users,
} from "@lucide/vue";

import { ApiClientError } from "@/api/client";
import { listDatasources } from "@/api/datasources";
import {
  callMcpTool,
  createAccessPolicy,
  createMcpServer,
  createSchedule,
  deleteAccessPolicy,
  deleteMcpServer,
  deleteSchedule,
  listAccessPolicies,
  listMcpServers,
  listMetricGrants,
  listSchedules,
  replaceMetricGrants,
  runScheduleNow,
} from "@/api/governance";
import type {
  AccessPolicy,
  AccessRole,
  McpServerSummary,
  MetricGrant,
  ScheduledJob,
} from "@/api/governance";
import type { DataSource } from "@/api/types";
import {
  createApiKey,
  downloadAuditCsv,
  getEnterpriseUsage,
  listApiKeys,
  revokeApiKey,
} from "@/api/enterprise";
import type { ApiKeyScope, ApiKeySummary, EnterpriseUsage } from "@/api/enterprise";
import { downloadBlob } from "@/lib/dataExport";
import { useAuthStore } from "@/stores/authStore";

const auth = useAuthStore();

const usage = ref<EnterpriseUsage | null>(null);
const keys = ref<ApiKeySummary[]>([]);
const loading = ref(false);
const errorMessage = ref("");
const actionError = ref("");
const newKeyName = ref("");
const newKeyScopes = reactive<Record<ApiKeyScope, boolean>>({ read: true, write: true });
const creating = ref(false);
const freshKey = ref<{ name: string; key: string } | null>(null);
const exporting = ref(false);

const datasources = ref<DataSource[]>([]);
const policies = ref<AccessPolicy[]>([]);
const grants = ref<MetricGrant[]>([]);
const mcpServers = ref<McpServerSummary[]>([]);
const jobs = ref<ScheduledJob[]>([]);
const policyBusy = ref(false);
const grantBusy = ref(false);
const mcpBusy = ref(false);
const jobBusy = ref(false);
const mcpResult = ref("");
const lastRunMarkdown = ref("");
const policyForm = reactive({
  role: "analyst" as AccessRole,
  datasourceId: "",
  tableName: "dataset",
  rowFilter: "",
  maskColumns: "",
});
const grantForm = reactive({ role: "analyst" as AccessRole, datasourceId: "", metrics: "" });
const mcpForm = reactive({ name: "", endpoint: "", tools: "", authEnv: "" });
const jobForm = reactive({
  kind: "anomaly_scan" as "anomaly_scan" | "weekly_report",
  datasourceId: "",
  spec: "every:60",
});
const mcpCallForm = reactive({ serverId: "", tool: "", args: "{}" });

const isAdmin = computed(() => auth.user?.role === "enterprise_admin");
const canExport = computed(() => auth.user?.role !== "viewer");

function describeError(caught: unknown): string {
  if (caught instanceof ApiClientError) {
    const messages: Record<string, string> = {
      ROLE_FORBIDDEN: "当前角色无权执行该操作",
      AUTH_REQUIRED: "登录状态已失效，请重新登录",
      QUOTA_EXCEEDED: "本月分析配额已用尽",
      API_KEY_NOT_FOUND: "该 API Key 不存在或已被清理",
      VALIDATION_ERROR: "提交内容不合法，请检查后重试",
    };
    return messages[caught.code] ?? caught.message;
  }
  return caught instanceof Error ? caught.message : "请求失败，请稍后重试";
}

function datasourceName(id: string | null): string {
  if (!id) return "全部数据源";
  return datasources.value.find((item) => item.id === id)?.name ?? id;
}

function roleLabel(role: AccessRole): string {
  if (role === "enterprise_admin") return "企业管理员";
  if (role === "analyst") return "分析师";
  return "查看者";
}

function jobKindLabel(kind: ScheduledJob["kind"]): string {
  return kind === "weekly_report" ? "自动周报" : "异常扫描";
}

function formatNumber(value: number | null | undefined): string {
  return (value ?? 0).toLocaleString("zh-CN");
}

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function quotaText(used: number, quota: number | null, unit: string): string {
  return quota === null ? `本月 ${used} ${unit} · 未设置上限` : `本月 ${used} / ${quota} ${unit}`;
}

function quotaRatio(used: number, quota: number | null): number {
  if (quota === null || quota <= 0) return 0;
  return Math.min(Math.round((used / quota) * 100), 100);
}

function scopeLabel(scopes: ApiKeyScope[]): string {
  const read = scopes.includes("read");
  const write = scopes.includes("write");
  if (read && write) return "读写";
  return read ? "只读" : "写";
}

async function loadUsage(): Promise<void> {
  usage.value = await getEnterpriseUsage();
}

async function loadKeys(): Promise<void> {
  if (!isAdmin.value) return;
  const result = await listApiKeys();
  keys.value = result.items;
}

async function loadGovernance(): Promise<void> {
  if (!isAdmin.value) return;
  const [policyResult, grantResult, mcpResultList, jobResult, sourceResult] =
    await Promise.allSettled([
      listAccessPolicies(),
      listMetricGrants(),
      listMcpServers(),
      listSchedules(),
      listDatasources(1, 100),
    ]);
  if (policyResult.status === "fulfilled") policies.value = policyResult.value.items;
  if (grantResult.status === "fulfilled") grants.value = grantResult.value.items;
  if (mcpResultList.status === "fulfilled") mcpServers.value = mcpResultList.value.items;
  if (jobResult.status === "fulfilled") jobs.value = jobResult.value.items;
  if (sourceResult.status === "fulfilled") datasources.value = sourceResult.value.items;
}

async function reload(): Promise<void> {
  if (loading.value) return;
  loading.value = true;
  errorMessage.value = "";
  actionError.value = "";
  try {
    await Promise.all([loadUsage(), loadKeys(), loadGovernance()]);
  } catch (caught) {
    errorMessage.value = describeError(caught);
  } finally {
    loading.value = false;
  }
}

async function submitKey(): Promise<void> {
  const name = newKeyName.value.trim();
  if (name.length === 0 || creating.value) return;
  const scopes: ApiKeyScope[] = [];
  if (newKeyScopes.read) scopes.push("read");
  if (newKeyScopes.write) scopes.push("write");
  if (scopes.length === 0) {
    actionError.value = "至少选择一个权限范围";
    return;
  }
  creating.value = true;
  actionError.value = "";
  try {
    const created = await createApiKey({ name, scopes });
    freshKey.value = { name: created.name, key: created.key };
    newKeyName.value = "";
    await loadKeys();
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    creating.value = false;
  }
}

async function removeKey(item: ApiKeySummary): Promise<void> {
  if (!window.confirm(`撤销「${item.name}」后，使用该 Key 的调用会立即失效，确认继续？`)) {
    return;
  }
  actionError.value = "";
  try {
    await revokeApiKey(item.id);
    await loadKeys();
  } catch (caught) {
    actionError.value = describeError(caught);
  }
}

async function exportAudit(): Promise<void> {
  if (exporting.value || !canExport.value) return;
  exporting.value = true;
  actionError.value = "";
  try {
    const { blob, filename } = await downloadAuditCsv();
    downloadBlob(blob, filename ?? "audit.csv");
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    exporting.value = false;
  }
}

async function copyFreshKey(): Promise<void> {
  if (freshKey.value === null) return;
  try {
    await navigator.clipboard.writeText(freshKey.value.key);
  } catch {
    actionError.value = "复制失败，请手动选择密钥文本复制";
  }
}

async function submitPolicy(): Promise<void> {
  if (policyBusy.value) return;
  policyBusy.value = true;
  actionError.value = "";
  try {
    await createAccessPolicy({
      role: policyForm.role,
      datasource_id: policyForm.datasourceId || null,
      table_name: policyForm.tableName.trim() || null,
      row_filter: policyForm.rowFilter.trim() || null,
      mask_columns: policyForm.maskColumns
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
    });
    policyForm.rowFilter = "";
    policyForm.maskColumns = "";
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    policyBusy.value = false;
  }
}

async function removePolicy(policy: AccessPolicy): Promise<void> {
  actionError.value = "";
  try {
    await deleteAccessPolicy(policy.id);
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  }
}

async function submitGrant(): Promise<void> {
  if (grantBusy.value) return;
  grantBusy.value = true;
  actionError.value = "";
  try {
    await replaceMetricGrants({
      datasource_id: grantForm.datasourceId || null,
      role: grantForm.role,
      allowed_metrics: grantForm.metrics
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
    });
    grantForm.metrics = "";
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    grantBusy.value = false;
  }
}

async function submitMcpServer(): Promise<void> {
  if (mcpBusy.value) return;
  mcpBusy.value = true;
  actionError.value = "";
  try {
    await createMcpServer({
      name: mcpForm.name.trim(),
      endpoint: mcpForm.endpoint.trim(),
      allowed_tools: mcpForm.tools
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
      timeout_seconds: 15,
      auth_env_key: mcpForm.authEnv.trim() || null,
    });
    mcpForm.name = "";
    mcpForm.endpoint = "";
    mcpForm.tools = "";
    mcpForm.authEnv = "";
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    mcpBusy.value = false;
  }
}

async function removeMcpServer(server: McpServerSummary): Promise<void> {
  actionError.value = "";
  try {
    await deleteMcpServer(server.id);
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  }
}

async function runMcpTool(): Promise<void> {
  if (!mcpCallForm.serverId || !mcpCallForm.tool.trim()) return;
  mcpBusy.value = true;
  mcpResult.value = "";
  actionError.value = "";
  try {
    const args = JSON.parse(mcpCallForm.args || "{}") as Record<string, unknown>;
    const result = await callMcpTool(mcpCallForm.serverId, mcpCallForm.tool.trim(), args);
    mcpResult.value = `${result.is_error ? "工具返回错误" : "调用成功"} · ${result.elapsed_ms}ms\n${result.content}`;
  } catch (caught) {
    actionError.value =
      caught instanceof SyntaxError ? "工具参数必须是合法 JSON" : describeError(caught);
  } finally {
    mcpBusy.value = false;
  }
}

async function submitJob(): Promise<void> {
  if (jobBusy.value) return;
  jobBusy.value = true;
  actionError.value = "";
  try {
    await createSchedule({
      kind: jobForm.kind,
      datasource_id: jobForm.datasourceId || null,
      schedule_spec: jobForm.spec.trim(),
      config: {},
    });
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    jobBusy.value = false;
  }
}

async function runJob(job: ScheduledJob): Promise<void> {
  if (jobBusy.value) return;
  jobBusy.value = true;
  actionError.value = "";
  lastRunMarkdown.value = "";
  try {
    const run = await runScheduleNow(job.id);
    lastRunMarkdown.value = run.markdown ?? run.error_message ?? "任务已执行";
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  } finally {
    jobBusy.value = false;
  }
}

async function removeJob(job: ScheduledJob): Promise<void> {
  actionError.value = "";
  try {
    await deleteSchedule(job.id);
    await loadGovernance();
  } catch (caught) {
    actionError.value = describeError(caught);
  }
}

onMounted(reload);
</script>

<template>
  <section class="ent-page">
    <header class="ent-head">
      <div>
        <p class="ent-eyebrow"><ShieldCheck :size="14" />企业治理</p>
        <h1>用量、配额与接口凭据</h1>
        <p class="ent-sub">
          {{ auth.enterprise?.name ?? "当前企业" }} · {{ auth.enterprise?.code ?? "—" }} ·
          当前身份 {{ auth.roleLabel }}
        </p>
      </div>
      <button class="ent-btn" type="button" :disabled="loading" @click="reload">
        <LoaderCircle v-if="loading" :size="15" class="ent-spin" />
        <RefreshCw v-else :size="15" />
        刷新
      </button>
    </header>

    <p v-if="errorMessage" class="ent-alert">{{ errorMessage }}</p>
    <p v-else-if="!canExport" class="ent-alert soft">
      当前身份为查看者：可以浏览用量与审计结果，不能新建分析、导出审计或管理接口凭据。
    </p>

    <div class="ent-cards">
      <article class="ent-card">
        <span class="ent-card-icon"><Gauge :size="16" /></span>
        <div>
          <small>本月分析次数</small>
          <strong>{{ formatNumber(usage?.runs_used) }}</strong>
          <em>{{ quotaText(usage?.runs_used ?? 0, usage?.monthly_run_quota ?? null, "次") }}</em>
          <div
            v-if="usage && usage.monthly_run_quota !== null"
            class="ent-bar"
            :aria-label="`分析次数配额已使用 ${quotaRatio(usage.runs_used, usage.monthly_run_quota)}%`"
          >
            <span :style="{ width: `${quotaRatio(usage.runs_used, usage.monthly_run_quota)}%` }" />
          </div>
        </div>
      </article>
      <article class="ent-card">
        <span class="ent-card-icon"><Gauge :size="16" /></span>
        <div>
          <small>本月 Token</small>
          <strong>{{ formatNumber(usage?.tokens_used) }}</strong>
          <em>{{ quotaText(usage?.tokens_used ?? 0, usage?.monthly_token_quota ?? null, "Token") }}</em>
          <div
            v-if="usage && usage.monthly_token_quota !== null"
            class="ent-bar"
            :aria-label="`Token 配额已使用 ${quotaRatio(usage.tokens_used, usage.monthly_token_quota)}%`"
          >
            <span :style="{ width: `${quotaRatio(usage.tokens_used, usage.monthly_token_quota)}%` }" />
          </div>
        </div>
      </article>
      <article class="ent-card">
        <span class="ent-card-icon"><Users :size="16" /></span>
        <div>
          <small>企业成员</small>
          <strong>{{ formatNumber(usage?.member_count) }}</strong>
          <em>
            配额周期 {{ usage ? `${formatDate(usage.period_start)} 起` : "自然月" }}
          </em>
        </div>
      </article>
      <article class="ent-card">
        <span class="ent-card-icon"><Download :size="16" /></span>
        <div>
          <small>审计导出</small>
          <strong class="ent-card-value">Run 级 CSV</strong>
          <em>不含 SQL 原文与模型凭据</em>
          <button
            class="ent-btn small"
            type="button"
            :disabled="!canExport || exporting"
            @click="exportAudit"
          >
            <LoaderCircle v-if="exporting" :size="13" class="ent-spin" />
            <Download v-else :size="13" />
            导出审计
          </button>
        </div>
      </article>
    </div>

    <p v-if="actionError" class="ent-alert">{{ actionError }}</p>

    <section v-if="isAdmin" class="ent-panel">
      <header class="ent-panel-head">
        <div>
          <h2><KeyRound :size="15" />API Key</h2>
          <p>用于 /v1 开放接口；明文只在创建时展示一次，服务端只保存 SHA-256 摘要。</p>
        </div>
      </header>

      <div class="ent-key-form">
        <input
          v-model="newKeyName"
          type="text"
          maxlength="80"
          placeholder="密钥用途，例如：报表系统对接"
          @keyup.enter="submitKey"
        />
        <label class="ent-check">
          <input v-model="newKeyScopes.read" type="checkbox" />只读
        </label>
        <label class="ent-check">
          <input v-model="newKeyScopes.write" type="checkbox" />读写
        </label>
        <button class="ent-btn" type="button" :disabled="creating || newKeyName.trim().length === 0" @click="submitKey">
          <LoaderCircle v-if="creating" :size="14" class="ent-spin" />
          生成密钥
        </button>
      </div>

      <div v-if="freshKey" class="ent-fresh">
        <div>
          <strong>请立即复制「{{ freshKey.name }}」的密钥</strong>
          <p>关闭后无法再次查看，只能重新生成。</p>
        </div>
        <code>{{ freshKey.key }}</code>
        <div class="ent-fresh-actions">
          <button class="ent-btn small" type="button" @click="copyFreshKey">复制</button>
          <button class="ent-btn small ghost" type="button" @click="freshKey = null">我已保存</button>
        </div>
      </div>

      <p v-if="keys.length === 0" class="ent-empty">还没有 API Key</p>
      <table v-else class="ent-table">
        <thead>
          <tr>
            <th>名称</th>
            <th>前缀</th>
            <th>权限</th>
            <th>创建时间</th>
            <th>最近使用</th>
            <th>状态</th>
            <th class="ent-right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in keys" :key="item.id">
            <td>{{ item.name }}</td>
            <td><code>{{ item.prefix }}…</code></td>
            <td>{{ scopeLabel(item.scopes) }}</td>
            <td>{{ formatDate(item.created_at) }}</td>
            <td>{{ formatDate(item.last_used_at) }}</td>
            <td>
              <span class="ent-status" :class="item.revoked_at ? 'off' : 'on'">
                {{ item.revoked_at ? "已撤销" : "可用" }}
              </span>
            </td>
            <td class="ent-right">
              <button
                class="ent-btn small ghost danger"
                type="button"
                :disabled="item.revoked_at !== null"
                @click="removeKey(item)"
              >
                <Trash2 :size="13" />撤销
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <section v-else class="ent-panel ent-panel-muted">
      <h2><KeyRound :size="15" />API Key</h2>
      <p>仅企业管理员可以查看和生成 API Key。需要对接外部系统时，请联系企业管理员。</p>
    </section>

    <template v-if="isAdmin">
      <section class="ent-panel">
        <header class="ent-panel-head">
          <div>
            <h2>访问策略</h2>
            <p>按角色限制行与列；行过滤只允许列比较、IN、BETWEEN、LIKE 与逻辑组合。</p>
          </div>
        </header>
        <div class="ent-form-grid">
          <select v-model="policyForm.role">
            <option value="analyst">分析师</option>
            <option value="viewer">查看者</option>
            <option value="enterprise_admin">企业管理员</option>
          </select>
          <select v-model="policyForm.datasourceId">
            <option value="">全部数据源</option>
            <option v-for="item in datasources" :key="item.id" :value="item.id">
              {{ item.name }}
            </option>
          </select>
          <input v-model="policyForm.tableName" placeholder="表名（留空表示全部表）" />
          <input v-model="policyForm.rowFilter" placeholder="行过滤，例如 region = '华东'" />
          <input v-model="policyForm.maskColumns" placeholder="遮蔽列，逗号分隔" />
          <button class="ent-btn" type="button" :disabled="policyBusy" @click="submitPolicy">
            保存策略
          </button>
        </div>
        <p v-if="policies.length === 0" class="ent-empty">还没有访问策略</p>
        <table v-else class="ent-table">
          <thead>
            <tr>
              <th>角色</th>
              <th>数据源</th>
              <th>表</th>
              <th>行过滤</th>
              <th>遮蔽列</th>
              <th>状态</th>
              <th class="ent-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in policies" :key="item.id">
              <td>{{ roleLabel(item.role) }}</td>
              <td>{{ datasourceName(item.datasource_id) }}</td>
              <td>{{ item.table_name ?? "全部表" }}</td>
              <td><code>{{ item.row_filter ?? "—" }}</code></td>
              <td>{{ item.mask_columns.length ? item.mask_columns.join("、") : "—" }}</td>
              <td>
                <span class="ent-status" :class="item.enabled ? 'on' : 'off'">
                  {{ item.enabled ? "生效中" : "已停用" }}
                </span>
              </td>
              <td class="ent-right">
                <button class="ent-btn small ghost danger" type="button" @click="removePolicy(item)">
                  <Trash2 :size="13" />删除
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="ent-panel">
        <header class="ent-panel-head">
          <div>
            <h2>指标授权</h2>
            <p>填写允许的指标 ID；留空表示清除限制。只影响语义内核与 Context Pack。</p>
          </div>
        </header>
        <div class="ent-form-grid">
          <select v-model="grantForm.role">
            <option value="analyst">分析师</option>
            <option value="viewer">查看者</option>
            <option value="enterprise_admin">企业管理员</option>
          </select>
          <select v-model="grantForm.datasourceId">
            <option value="">全部数据源</option>
            <option v-for="item in datasources" :key="item.id" :value="item.id">
              {{ item.name }}
            </option>
          </select>
          <input v-model="grantForm.metrics" placeholder="指标 ID，逗号分隔，例如 sales_amount,order_count" />
          <button class="ent-btn" type="button" :disabled="grantBusy" @click="submitGrant">
            保存授权
          </button>
        </div>
        <p v-if="grants.length === 0" class="ent-empty">没有指标限制，所有指标可用</p>
        <table v-else class="ent-table">
          <thead>
            <tr>
              <th>角色</th>
              <th>数据源</th>
              <th>允许指标</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in grants" :key="`${item.role}-${item.datasource_id ?? 'all'}`">
              <td>{{ roleLabel(item.role) }}</td>
              <td>{{ datasourceName(item.datasource_id) }}</td>
              <td>{{ item.allowed_metrics.join("、") }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="ent-panel">
        <header class="ent-panel-head">
          <div>
            <h2>定时任务</h2>
            <p>支持 every:分钟 / daily:HH:MM / weekly:1-7:HH:MM；到期后自动执行异常扫描或周报。</p>
          </div>
        </header>
        <div class="ent-form-grid">
          <select v-model="jobForm.kind">
            <option value="anomaly_scan">异常扫描</option>
            <option value="weekly_report">自动周报</option>
          </select>
          <select v-model="jobForm.datasourceId">
            <option value="">自动选择数据源</option>
            <option v-for="item in datasources" :key="item.id" :value="item.id">
              {{ item.name }}
            </option>
          </select>
          <input v-model="jobForm.spec" placeholder="every:60" />
          <button class="ent-btn" type="button" :disabled="jobBusy" @click="submitJob">
            新建任务
          </button>
        </div>
        <p v-if="jobs.length === 0" class="ent-empty">还没有定时任务</p>
        <table v-else class="ent-table">
          <thead>
            <tr>
              <th>类型</th>
              <th>数据源</th>
              <th>计划</th>
              <th>下次执行</th>
              <th>上次执行</th>
              <th class="ent-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in jobs" :key="item.id">
              <td>{{ jobKindLabel(item.kind) }}</td>
              <td>{{ datasourceName(item.datasource_id) }}</td>
              <td><code>{{ item.schedule_spec }}</code></td>
              <td>{{ formatDate(item.next_run_at) }}</td>
              <td>{{ formatDate(item.last_run_at) }}</td>
              <td class="ent-right">
                <button class="ent-btn small" type="button" :disabled="jobBusy" @click="runJob(item)">
                  立即执行
                </button>
                <button class="ent-btn small ghost danger" type="button" @click="removeJob(item)">
                  删除
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <pre v-if="lastRunMarkdown" class="ent-pre">{{ lastRunMarkdown }}</pre>
      </section>

      <section class="ent-panel">
        <header class="ent-panel-head">
          <div>
            <h2>MCP 服务</h2>
            <p>只允许调用白名单工具；凭据只保存环境变量名，值不进入数据库与响应。</p>
          </div>
        </header>
        <div class="ent-form-grid">
          <input v-model="mcpForm.name" placeholder="服务名称" />
          <input v-model="mcpForm.endpoint" placeholder="https://mcp.example.com/mcp" />
          <input v-model="mcpForm.tools" placeholder="允许工具，逗号分隔" />
          <input v-model="mcpForm.authEnv" placeholder="凭据环境变量名，例如 MCP_TOKEN" />
          <button class="ent-btn" type="button" :disabled="mcpBusy" @click="submitMcpServer">
            登记服务
          </button>
        </div>
        <p v-if="mcpServers.length === 0" class="ent-empty">还没有登记 MCP 服务</p>
        <table v-else class="ent-table">
          <thead>
            <tr>
              <th>名称</th>
              <th>地址</th>
              <th>白名单</th>
              <th>凭据</th>
              <th class="ent-right">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in mcpServers" :key="item.id">
              <td>{{ item.name }}</td>
              <td><code>{{ item.endpoint }}</code></td>
              <td>{{ item.allowed_tools.join("、") }}</td>
              <td>{{ item.has_credential ? "已配置" : "未配置" }}</td>
              <td class="ent-right">
                <button class="ent-btn small ghost danger" type="button" @click="removeMcpServer(item)">
                  删除
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="mcpServers.length" class="ent-form-grid">
          <select v-model="mcpCallForm.serverId">
            <option value="">选择服务</option>
            <option v-for="item in mcpServers" :key="item.id" :value="item.id">{{ item.name }}</option>
          </select>
          <input v-model="mcpCallForm.tool" placeholder="工具名" />
          <input v-model="mcpCallForm.args" placeholder='参数 JSON，例如 {"query":"营收"}' />
          <button class="ent-btn" type="button" :disabled="mcpBusy" @click="runMcpTool">
            调用工具
          </button>
        </div>
        <pre v-if="mcpResult" class="ent-pre">{{ mcpResult }}</pre>
      </section>
    </template>
  </section>
</template>

<style scoped>
.ent-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 26px 30px 42px;
  color: var(--workspace-text);
}

.ent-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 18px;
}

.ent-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 6px;
  font-size: 12px;
  letter-spacing: .14em;
  text-transform: uppercase;
  color: var(--workspace-text-muted);
}

.ent-head h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
}

.ent-sub {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--workspace-text-muted);
}

.ent-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 14px;
  border: 1px solid var(--workspace-border);
  border-radius: var(--workspace-radius);
  background: var(--workspace-surface-subtle);
  color: var(--workspace-text);
  font-size: 13px;
  cursor: pointer;
  transition: border-color .18s ease, background .18s ease;
}

.ent-btn:hover:not(:disabled) {
  border-color: var(--workspace-border-strong);
  background: var(--workspace-surface-hover);
}

.ent-btn:disabled {
  opacity: .5;
  cursor: not-allowed;
}

.ent-btn.small {
  margin-top: 8px;
  padding: 5px 10px;
  font-size: 12px;
}

.ent-btn.ghost {
  background: transparent;
}

.ent-btn.danger {
  color: var(--destructive);
}

.ent-alert {
  margin: 0;
  padding: 10px 14px;
  border: 1px solid var(--workspace-code-error-border);
  border-radius: var(--workspace-radius);
  background: var(--workspace-code-error-background);
  color: var(--workspace-code-error-text);
  font-size: 13px;
}

.ent-alert.soft {
  border-color: var(--workspace-border);
  background: var(--workspace-surface-subtle);
  color: var(--workspace-text-muted);
}

.ent-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
}

.ent-card {
  display: flex;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--workspace-border);
  border-radius: var(--workspace-radius-lg);
  background: var(--workspace-surface);
}

.ent-card-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: var(--workspace-surface-inset);
  color: var(--workspace-focus);
}

.ent-card small {
  display: block;
  font-size: 12px;
  color: var(--workspace-text-muted);
}

.ent-card strong {
  display: block;
  margin: 4px 0 2px;
  font-size: 22px;
  font-weight: 600;
}

.ent-card strong.ent-card-value {
  font-size: 16px;
}

.ent-card em {
  display: block;
  font-size: 12px;
  font-style: normal;
  color: var(--workspace-text-subtle);
}

.ent-bar {
  margin-top: 8px;
  height: 4px;
  border-radius: 999px;
  background: var(--workspace-surface-inset);
  overflow: hidden;
}

.ent-bar span {
  display: block;
  height: 100%;
  background: var(--workspace-focus);
}

.ent-panel {
  padding: 18px;
  border: 1px solid var(--workspace-border);
  border-radius: var(--workspace-radius-lg);
  background: var(--workspace-surface);
}

.ent-panel-muted {
  color: var(--workspace-text-muted);
}

.ent-panel-head h2,
.ent-panel-muted h2 {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--workspace-text);
}

.ent-panel-head p,
.ent-panel-muted p {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--workspace-text-muted);
}

.ent-key-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 14px 0;
}

.ent-key-form input[type="text"] {
  flex: 1 1 240px;
  min-width: 200px;
  padding: 8px 12px;
  border: 1px solid var(--workspace-border);
  border-radius: var(--workspace-radius);
  background: var(--workspace-surface-inset);
  color: var(--workspace-text);
  font-size: 13px;
}

.ent-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--workspace-text-muted);
}

.ent-fresh {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
  padding: 12px 14px;
  border: 1px dashed var(--workspace-focus);
  border-radius: var(--workspace-radius);
  background: var(--workspace-surface-inset);
}

.ent-fresh p {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--workspace-text-muted);
}

.ent-fresh code {
  flex: 1 1 320px;
  padding: 6px 10px;
  border-radius: var(--workspace-radius-sm);
  background: var(--workspace-code-background);
  color: var(--workspace-code-text);
  font-size: 12.5px;
  word-break: break-all;
}

.ent-fresh-actions {
  display: inline-flex;
  gap: 8px;
}

.ent-empty {
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--workspace-text-subtle);
}

.ent-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.ent-table th,
.ent-table td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--workspace-border);
  text-align: left;
  vertical-align: middle;
}

.ent-table th {
  font-size: 12px;
  font-weight: 500;
  color: var(--workspace-text-muted);
  background: var(--workspace-table-header);
}

.ent-table tbody tr:hover {
  background: var(--workspace-table-row-hover);
}

.ent-table code {
  font-size: 12px;
  color: var(--workspace-text-muted);
}

.ent-right {
  text-align: right;
}

.ent-status {
  display: inline-flex;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
}

.ent-status.on {
  background: rgb(118 183 160 / 18%);
  color: var(--success);
}

.ent-status.off {
  background: rgb(155 164 178 / 14%);
  color: var(--workspace-text-subtle);
}

.ent-form-grid {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin: 14px 0;
}

.ent-form-grid input,
.ent-form-grid select {
  flex: 1 1 180px;
  min-width: 140px;
  padding: 7px 10px;
  border: 1px solid var(--workspace-border);
  border-radius: var(--workspace-radius);
  background: var(--workspace-surface-inset);
  color: var(--workspace-text);
  font-size: 12.5px;
}

.ent-form-grid .ent-btn {
  flex: 0 0 auto;
}

.ent-pre {
  margin: 14px 0 0;
  padding: 12px 14px;
  max-height: 260px;
  overflow: auto;
  border: 1px solid var(--workspace-code-border);
  border-radius: var(--workspace-radius);
  background: var(--workspace-code-background);
  color: var(--workspace-code-text);
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
}

.ent-spin {
  animation: ent-spin 1s linear infinite;
}

@keyframes ent-spin {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 720px) {
  .ent-page {
    padding: 20px 16px 32px;
  }

  .ent-head {
    flex-direction: column;
  }
}
</style>
