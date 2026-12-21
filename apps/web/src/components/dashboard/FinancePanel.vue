<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Download, RefreshCw, TrendingDown, TrendingUp, Upload, Wallet } from "@lucide/vue";

import { getDiagnosisCapabilities, runDiagnosis } from "@/api/diagnosis";
import type { DiagnosisCapabilities, DiagnosisColumn, DiagnosisResult } from "@/api/diagnosis";
import { downloadCsv, todayStamp } from "@/lib/dataExport";
import { formatAmount, formatPct, formatSigned } from "@/lib/insightFormat";

const props = defineProps<{
  datasourceId: string | null;
  datasourceName?: string;
}>();

const emit = defineEmits<{
  (event: "open-scenario", payload: { metric: string; dimension: string; time_column: string }): void;
  (event: "upload"): void;
}>();

/** 财务类字段识别：收入、成本、费用、利润、金额、回款、余额等。 */
const FINANCE_PATTERN =
  /收入|营收|营业|成本|费用|利润|毛利|净利|回款|金额|流水|余额|现金|付款|支付|revenue|income|profit|cost|expense|amount|balance|sales|gmv|payment|cash|turnover|margin/i;

const contributionStatusLabels: Record<string, string> = {
  supported: "多期一致",
  contradicting: "有反证",
  unknown: "待观察",
};
const hypothesisStatusLabels: Record<string, string> = {
  leading: "主要可能",
  supporting: "有支持",
  contradicted: "被反证",
  unknown: "待验证",
  rejected: "已排除",
};
const verificationLabels: Record<string, string> = {
  valid: "通过",
  invalid: "未通过",
  insufficient: "样本不足",
};

const capabilities = ref<DiagnosisCapabilities | null>(null);
const loading = ref(false);
const running = ref(false);
const error = ref<string | null>(null);
const metric = ref("");
const dimension = ref("");
const timeColumn = ref("");
const topN = ref(8);
const result = ref<DiagnosisResult | null>(null);
let requestSeq = 0;

function isFinanceColumn(column: DiagnosisColumn): boolean {
  return FINANCE_PATTERN.test(column.name) || FINANCE_PATTERN.test(column.label);
}

const financialMeasures = computed(() =>
  (capabilities.value?.measures ?? []).filter(isFinanceColumn),
);
const hasFinanceField = computed(() => financialMeasures.value.length > 0);
const ready = computed(
  () => Boolean(capabilities.value?.ready && metric.value && dimension.value && timeColumn.value),
);

const sortedContributions = computed(() =>
  [...(result.value?.contributions ?? [])].sort((left, right) => left.delta - right.delta),
);
const drags = computed(() => sortedContributions.value.filter((item) => item.delta < 0).slice(0, 3));
const lifts = computed(() =>
  sortedContributions.value
    .filter((item) => item.delta > 0)
    .sort((left, right) => right.delta - left.delta)
    .slice(0, 3),
);
const maxAbsDelta = computed(() => {
  const values = (result.value?.contributions ?? []).map((item) => Math.abs(item.delta));
  return Math.max(1, ...values);
});
const topHypotheses = computed(() => (result.value?.hypotheses ?? []).slice(0, 3));

function barWidth(delta: number): string {
  return `${Math.max(4, Math.round((Math.abs(delta) / maxAbsDelta.value) * 100))}%`;
}

function statusTone(status: string): string {
  if (status === "supported" || status === "leading" || status === "valid") return "is-good";
  if (status === "contradicting" || status === "contradicted" || status === "invalid") return "is-bad";
  if (status === "rejected") return "is-bad";
  return "is-warn";
}

async function load(): Promise<void> {
  const seq = ++requestSeq;
  result.value = null;
  error.value = null;
  if (props.datasourceId === null) {
    capabilities.value = null;
    return;
  }
  loading.value = true;
  try {
    const caps = await getDiagnosisCapabilities(props.datasourceId);
    if (seq !== requestSeq) return;
    capabilities.value = caps;
    const finance = caps.measures.filter(isFinanceColumn);
    metric.value = (finance[0] ?? caps.default_measure ?? caps.measures[0])?.name ?? "";
    dimension.value = caps.default_dimension ?? caps.dimensions[0]?.name ?? "";
    timeColumn.value = caps.default_time_column ?? caps.time_columns[0]?.name ?? "";
    if (caps.ready && metric.value && dimension.value && timeColumn.value) {
      await execute(seq);
    }
  } catch (caught) {
    if (seq !== requestSeq) return;
    capabilities.value = null;
    error.value = caught instanceof Error ? caught.message : "财务字段识别失败";
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

async function execute(seq = requestSeq): Promise<void> {
  const datasourceId = props.datasourceId;
  if (!datasourceId || !ready.value) return;
  running.value = true;
  error.value = null;
  try {
    const data = await runDiagnosis(datasourceId, {
      metric: metric.value,
      dimension: dimension.value,
      time_column: timeColumn.value,
      top_n: topN.value,
    });
    if (seq !== requestSeq) return;
    result.value = data;
  } catch (caught) {
    if (seq !== requestSeq) return;
    result.value = null;
    error.value = caught instanceof Error ? caught.message : "财务分析执行失败";
  } finally {
    if (seq === requestSeq) running.value = false;
  }
}

watch(
  () => props.datasourceId,
  () => {
    void load();
  },
  { immediate: true },
);

function openScenario(): void {
  const data = result.value;
  if (!data) return;
  emit("open-scenario", {
    metric: data.metric_name,
    dimension: data.dimension_name,
    time_column: data.time_column,
  });
}

function downloadTemplate(): void {
  const rows = [
    ["月份", "部门", "收入", "成本", "费用"],
    ["2026-01", "华东销售部", "120000", "72000", "18000"],
    ["2026-01", "华南销售部", "86000", "56000", "14000"],
    ["2026-02", "华东销售部", "132000", "78000", "19000"],
    ["2026-02", "华南销售部", "79000", "53000", "15000"],
  ];
  downloadCsv(`财务分析模板-${todayStamp()}.csv`, rows.map((row) => row.join(",")).join("\r\n"));
}
</script>

<template>
  <section class="module-stack finance-panel">
    <header class="page-heading module-heading">
      <div>
        <div class="eyebrow"><i />FINANCE ANALYTICS</div>
        <h1>财务分析 <span>让每一笔钱都说清楚。</span></h1>
        <p>识别收入、成本、费用、利润等财务字段，自动给出环比变化、拖累与拉动分组、可能原因和情景推演。</p>
      </div>
      <div class="heading-actions">
        <button
          type="button"
          class="outline-action interactive"
          :disabled="loading || !hasFinanceField"
          @click="load"
        >
          <RefreshCw :size="14" />重新分析
        </button>
      </div>
    </header>

    <section v-if="!datasourceId" class="panel module-panel">
      <div class="data-empty">
        <Wallet :size="24" />
        <strong>还没有可分析的财务数据源</strong>
        <span>先在「数据资产」接入含金额与时间字段的数据，再回到这里做财务分析。</span>
        <button type="button" class="outline-action interactive" @click="emit('upload')">
          <Upload :size="14" />接入财务数据
        </button>
      </div>
    </section>

    <section v-else-if="loading" class="panel module-panel">
      <div class="data-empty">
        <RefreshCw :size="20" />
        <strong>正在识别财务字段并计算指标…</strong>
      </div>
    </section>

    <section v-else-if="capabilities && !capabilities.ready" class="panel module-panel">
      <div class="data-empty">
        <Wallet :size="24" />
        <strong>当前数据源暂不可分析</strong>
        <span>{{ capabilities.message || "请先完成数据源检查并确认真实字段。" }}</span>
      </div>
    </section>

    <section v-else-if="capabilities && !hasFinanceField" class="panel module-panel">
      <div class="data-empty">
        <Wallet :size="24" />
        <strong>当前数据源未识别到财务类字段</strong>
        <span>
          {{ datasourceName || capabilities.datasource_name }} 中没有收入、成本、费用、利润或金额类字段。
          接入含「月份 / 部门 / 收入 / 成本 / 费用」等列的财务数据后，这里会自动生成财务总览、环比与归因分析。
        </span>
        <div class="fin-empty-actions">
          <button type="button" class="outline-action interactive" @click="downloadTemplate">
            <Download :size="14" />下载财务数据模板 CSV
          </button>
          <button type="button" class="primary-action interactive" @click="emit('upload')">
            <Upload :size="14" />去接入财务数据
          </button>
        </div>
      </div>
    </section>

    <template v-else-if="capabilities && hasFinanceField">
      <section class="panel module-panel">
        <header class="panel-heading">
          <div>
            <div class="panel-kicker"><Wallet :size="13" />FINANCE SETTINGS</div>
            <h2>分析设置</h2>
          </div>
          <span class="module-chip">{{ datasourceName || capabilities.datasource_name }}</span>
        </header>
        <div class="module-form">
          <label class="module-field">
            <span>财务指标（合计）</span>
            <select v-model="metric" :disabled="running || !capabilities.ready">
              <option v-for="item in financialMeasures" :key="item.name" :value="item.name">
                {{ item.label }}
              </option>
            </select>
          </label>
          <label class="module-field">
            <span>按什么分组归因</span>
            <select v-model="dimension" :disabled="running || !capabilities.ready">
              <option v-for="item in capabilities.dimensions" :key="item.name" :value="item.name">
                {{ item.label }}
              </option>
            </select>
          </label>
          <label class="module-field">
            <span>按哪个时间字段（按月）</span>
            <select v-model="timeColumn" :disabled="running || !capabilities.ready">
              <option v-for="item in capabilities.time_columns" :key="item.name" :value="item.name">
                {{ item.label }}
              </option>
            </select>
          </label>
          <label class="module-field">
            <span>归因分组数</span>
            <select v-model.number="topN" :disabled="running">
              <option v-for="count in [5, 6, 8, 10, 12]" :key="count" :value="count">{{ count }} 组</option>
            </select>
          </label>
        </div>
        <p v-if="error" class="module-error">{{ error }}</p>
        <div class="module-actions">
          <button
            type="button"
            class="primary-action interactive"
            :disabled="running || !ready"
            @click="execute()"
          >
            <span v-if="running" class="spinner" />{{ running ? "分析中" : "重新分析" }}
          </button>
          <button
            v-if="result"
            type="button"
            class="outline-action interactive"
            @click="openScenario"
          >
            <TrendingUp :size="14" />带入情景模拟
          </button>
          <span class="module-hint">只接受可加总的求和指标；结论为贡献与关联，不构成因果或预测。</span>
        </div>
      </section>

      <template v-if="result">
        <section class="kpi-grid">
          <article class="kpi-card">
            <small>本期{{ result.metric_label }}</small>
            <strong class="num">{{ formatAmount(result.period.current_total) }}</strong>
            <em>{{ result.period.current_label }}</em>
          </article>
          <article class="kpi-card">
            <small>上期{{ result.metric_label }}</small>
            <strong class="num">{{ formatAmount(result.period.baseline_total) }}</strong>
            <em>{{ result.period.baseline_label }}</em>
          </article>
          <article class="kpi-card">
            <small>环比变化</small>
            <strong class="num" :class="result.period.delta >= 0 ? 'is-up' : 'is-down'">
              {{ formatPct(result.period.delta_pct) }}
            </strong>
            <em>{{ formatSigned(result.period.delta) }}</em>
          </article>
          <article class="kpi-card">
            <small>结论核对</small>
            <strong class="num">{{ result.verification.passed }} / {{ result.verification.total }}</strong>
            <em>{{ verificationLabels[result.verification.status] ?? result.verification.status }} · 置信 {{ Math.round(result.verification.confidence_level * 100) }}%</em>
          </article>
        </section>

        <section class="panel module-panel">
          <header class="panel-heading">
            <div>
              <div class="panel-kicker">ATTRIBUTION</div>
              <h2>{{ result.metric_label }} · 智能归因</h2>
            </div>
            <span class="module-chip">{{ result.dimension_label }} · {{ result.period.current_label }} vs {{ result.period.baseline_label }}</span>
          </header>
          <p class="fin-narrative">{{ result.narrative }}</p>

          <div class="fin-drivers">
            <div class="fin-driver-col">
              <header><TrendingDown :size="14" /><strong>主要拖累</strong><small>{{ drags.length ? "对整体变化向下拉动" : "没有拖累分组" }}</small></header>
              <div v-if="drags.length === 0" class="fin-driver-empty">本期没有分组出现下滑</div>
              <div v-for="item in drags" :key="item.group" class="fin-driver-row">
                <span class="fin-driver-name">{{ item.group }}</span>
                <div class="fin-driver-track"><i class="is-neg" :style="{ width: barWidth(item.delta) }" /></div>
                <strong class="num is-down">{{ formatSigned(item.delta) }}</strong>
              </div>
            </div>
            <div class="fin-driver-col">
              <header><TrendingUp :size="14" /><strong>主要拉动</strong><small>{{ lifts.length ? "对整体变化向上拉动" : "没有增长分组" }}</small></header>
              <div v-if="lifts.length === 0" class="fin-driver-empty">本期没有分组出现增长</div>
              <div v-for="item in lifts" :key="item.group" class="fin-driver-row">
                <span class="fin-driver-name">{{ item.group }}</span>
                <div class="fin-driver-track"><i class="is-pos" :style="{ width: barWidth(item.delta) }" /></div>
                <strong class="num is-up">{{ formatSigned(item.delta) }}</strong>
              </div>
            </div>
          </div>

          <div class="module-table">
            <div class="module-tr is-head fin-tr">
              <span>分组</span>
              <span>本期</span>
              <span>上期</span>
              <span>变化</span>
              <span>占比</span>
              <span>多期一致</span>
            </div>
            <div v-for="item in result.contributions" :key="item.group" class="module-tr fin-tr">
              <strong>{{ item.group }}</strong>
              <span class="num">{{ formatAmount(item.current_value) }}</span>
              <span class="num">{{ formatAmount(item.baseline_value) }}</span>
              <span class="num" :class="item.delta >= 0 ? 'is-up' : 'is-down'">{{ formatSigned(item.delta) }}</span>
              <span class="num">{{ item.share_pct === null ? "—" : formatPct(item.share_pct) }}</span>
              <span class="pill" :class="statusTone(item.status)">{{ contributionStatusLabels[item.status] ?? item.status }}</span>
            </div>
            <div v-if="result.others" class="module-tr fin-tr">
              <strong>{{ result.others.group }}</strong>
              <span class="num">{{ formatAmount(result.others.current_value) }}</span>
              <span class="num">{{ formatAmount(result.others.baseline_value) }}</span>
              <span class="num" :class="result.others.delta >= 0 ? 'is-up' : 'is-down'">{{ formatSigned(result.others.delta) }}</span>
              <span class="num">{{ result.others.share_pct === null ? "—" : formatPct(result.others.share_pct) }}</span>
              <span class="pill is-warn">其余分组</span>
            </div>
          </div>
        </section>

        <section v-if="topHypotheses.length" class="panel module-panel">
          <header class="panel-heading">
            <div>
              <div class="panel-kicker">HYPOTHESES</div>
              <h2>可能原因</h2>
            </div>
            <span class="module-chip">按证据打分排序</span>
          </header>
          <ul class="module-list">
            <li v-for="item in topHypotheses" :key="item.id" class="module-item">
              <div class="module-item-head">
                <span class="pill" :class="statusTone(item.status)">{{ hypothesisStatusLabels[item.status] ?? item.status }}</span>
                <strong>{{ item.text }}</strong>
                <small class="num">得分 {{ item.score.toFixed(2) }}</small>
              </div>
              <p v-if="item.supporting.length">支持证据：{{ item.supporting.join("、") }}</p>
              <p v-if="item.contradicting.length">反证：{{ item.contradicting.join("、") }}</p>
            </li>
          </ul>
          <p class="module-hint">
            以上为确定性归因与证据打分的候选解释，用于缩小排查范围，不构成因果证明。
          </p>
        </section>

        <p class="module-hint fin-foot">
          {{ result.datasource_name }} · {{ result.table }} · Schema v{{ result.schema_revision }} ·
          样本 {{ result.period.current_rows }} 条 · 数据缺失率 {{ (result.quality.missing_rate * 100).toFixed(1) }}% ·
          生成于 {{ result.generated_at }}
        </p>
      </template>
    </template>
  </section>
</template>

<style scoped>
.fin-empty-actions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 4px; }
.fin-narrative { margin: 0; color: var(--cb-text); font-size: 12.5px; line-height: 1.8; }
.fin-drivers { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
.fin-driver-col { display: grid; gap: 8px; border: 1px solid var(--cb-border); border-radius: 10px; background: var(--cb-panel-hi); padding: 12px 14px; }
.fin-driver-col > header { display: flex; align-items: center; gap: 6px; color: var(--cb-muted); }
.fin-driver-col > header strong { color: var(--cb-text); font-size: 12px; font-weight: 600; }
.fin-driver-col > header small { margin-left: auto; color: var(--cb-subtle); font-size: 10px; }
.fin-driver-empty { color: var(--cb-subtle); font-size: 11px; }
.fin-driver-row { display: grid; grid-template-columns: minmax(70px, 110px) minmax(0, 1fr) auto; align-items: center; gap: 8px; font-size: 11.5px; }
.fin-driver-name { overflow: hidden; color: var(--cb-text); text-overflow: ellipsis; white-space: nowrap; }
.fin-driver-track { height: 6px; overflow: hidden; border-radius: 999px; background: color-mix(in srgb, var(--cb-border) 70%, transparent); }
.fin-driver-track i { display: block; height: 100%; border-radius: inherit; }
.fin-driver-track i.is-neg { background: var(--cb-red); }
.fin-driver-track i.is-pos { background: var(--cb-green); }
.fin-tr { grid-template-columns: minmax(100px, 1.3fr) repeat(4, minmax(70px, 1fr)) minmax(70px, auto); }
.fin-foot { padding-top: 2px; }
@media (max-width: 900px) {
  .fin-drivers { grid-template-columns: minmax(0, 1fr); }
  .fin-tr { grid-template-columns: minmax(84px, 1.2fr) repeat(2, minmax(64px, 1fr)); }
  .fin-tr > span:nth-child(5), .fin-tr > span:nth-child(6), .fin-tr > :nth-child(5), .fin-tr > :nth-child(6) { display: none; }
}
</style>
