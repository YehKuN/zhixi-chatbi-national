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

async function reload(): Promise<void> {
  if (loading.value) return;
  loading.value = true;
  errorMessage.value = "";
  actionError.value = "";
  try {
    await Promise.all([loadUsage(), loadKeys()]);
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
