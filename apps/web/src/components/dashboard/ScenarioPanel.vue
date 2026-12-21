<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Plus, RefreshCw, SlidersHorizontal, Trash2 } from "@lucide/vue";

import { ApiClientError } from "@/api/client";
import { getDiagnosisCapabilities } from "@/api/diagnosis";
import type { DiagnosisCapabilities } from "@/api/diagnosis";
import { runWhatIf } from "@/api/insights";
import type { WhatIfAdjustment, WhatIfResult } from "@/api/insights";
import { formatAmount, formatPct, formatSigned } from "@/lib/insightFormat";

interface ScenarioSeed {
  metric: string;
  dimension: string;
  time_column: string;
  ts: number;
}

const props = defineProps<{
  datasourceId: string | null;
  datasourceName?: string;
  seed?: ScenarioSeed | null;
}>();

const capabilities = ref<DiagnosisCapabilities | null>(null);
const loading = ref(false);
const running = ref(false);
const error = ref<string | null>(null);
const metric = ref("");
const dimension = ref("");
const timeColumn = ref("");
const topN = ref(8);
const adjustments = ref<WhatIfAdjustment[]>([{ group: "", change_pct: 20 }]);
const result = ref<WhatIfResult | null>(null);
const availableGroups = ref<string[]>([]);
const appliedSeed = ref<number | null>(null);

const ready = computed(
  () => Boolean(capabilities.value?.ready && metric.value && dimension.value && timeColumn.value),
);

async function loadCapabilities(): Promise<void> {
  error.value = null;
  result.value = null;
  availableGroups.value = [];
  if (props.datasourceId === null) {
    capabilities.value = null;
    return;
  }
  loading.value = true;
  try {
    const caps = await getDiagnosisCapabilities(props.datasourceId);
    capabilities.value = caps;
    metric.value = caps.default_measure ?? caps.measures[0]?.name ?? "";
    dimension.value = caps.default_dimension ?? caps.dimensions[0]?.name ?? "";
    timeColumn.value = caps.default_time_column ?? caps.time_columns[0]?.name ?? "";
    applySeed();
  } catch (caught) {
    capabilities.value = null;
    error.value = caught instanceof Error ? caught.message : "诊断字段读取失败";
  } finally {
    loading.value = false;
  }
}

function applySeed(): void {
  const seed = props.seed;
  const caps = capabilities.value;
  if (!seed || !caps || seed.ts === appliedSeed.value) return;
  if (caps.measures.some((item) => item.name === seed.metric)) metric.value = seed.metric;
  if (caps.dimensions.some((item) => item.name === seed.dimension)) dimension.value = seed.dimension;
  if (caps.time_columns.some((item) => item.name === seed.time_column)) {
    timeColumn.value = seed.time_column;
  }
  appliedSeed.value = seed.ts;
}

watch(
  () => props.datasourceId,
  () => {
    void loadCapabilities();
  },
  { immediate: true },
);
watch(
  () => props.seed,
  () => {
    applySeed();
  },
);

function addRow(): void {
  if (adjustments.value.length < 12) adjustments.value.push({ group: "", change_pct: 10 });
}

function removeRow(index: number): void {
  if (adjustments.value.length > 1) adjustments.value.splice(index, 1);
}

function pickGroup(group: string): void {
  if (adjustments.value.some((row) => row.group === group)) return;
  const blank = adjustments.value.find((row) => row.group.trim() === "");
  if (blank) {
    blank.group = group;
    return;
  }
  if (adjustments.value.length < 12) adjustments.value.push({ group, change_pct: 10 });
}

async function simulate(): Promise<void> {
  if (!props.datasourceId || !ready.value) return;
  const clean = adjustments.value
    .map((row) => ({ group: row.group.trim(), change_pct: Number(row.change_pct) }))
    .filter((row) => row.group !== "" && Number.isFinite(row.change_pct));
  if (clean.length === 0) {
    error.value = "至少填写一个要调整的分组与幅度";
    return;
  }
  if (clean.some((row) => row.change_pct < -100 || row.change_pct > 500)) {
    error.value = "调整幅度需在 -100% 到 +500% 之间";
    return;
  }
  running.value = true;
  error.value = null;
  try {
    const data = await runWhatIf(props.datasourceId, {
      metric: metric.value,
      dimension: dimension.value,
      time_column: timeColumn.value,
      adjustments: clean,
      top_n: topN.value,
    });
    result.value = data;
    availableGroups.value = data.groups.map((item) => item.group);
  } catch (caught) {
    result.value = null;
    if (caught instanceof ApiClientError) {
      error.value = caught.message;
      const groups = caught.details.available_groups;
      if (Array.isArray(groups)) availableGroups.value = groups.map(String);
    } else {
      error.value = caught instanceof Error ? caught.message : "情景模拟失败";
    }
  } finally {
    running.value = false;
  }
}
</script>

<template>
  <section class="module-stack scenario-panel">
    <header class="page-heading module-heading">
      <div>
        <div class="eyebrow"><i />SCENARIO SIMULATION</div>
        <h1>情景模拟 <span>换个假设，先算结果。</span></h1>
        <p>在当前期分组数据上做线性调整，比较不同假设下的总额变化；只做确定性推演，不构成预测。</p>
      </div>
    </header>

    <section class="panel module-panel">
      <header class="panel-heading">
        <div>
          <div class="panel-kicker"><SlidersHorizontal :size="13" />ASSUMPTIONS</div>
          <h2>假设设置</h2>
        </div>
        <span class="module-chip">{{ datasourceName || capabilities?.datasource_name || "未选择数据源" }}</span>
      </header>

      <div v-if="!datasourceId" class="data-empty">
        <SlidersHorizontal :size="22" />
        <strong>还没有可推演的数据源</strong>
        <span>先在「数据资产」接入并确认遮蔽字段，再回到这里调整分组假设。</span>
      </div>
      <div v-else-if="loading" class="data-empty">
        <RefreshCw :size="20" />
        <strong>正在识别指标与维度…</strong>
      </div>
      <template v-else>
        <div class="module-form">
          <label class="module-field">
            <span>调整哪个指标（合计）</span>
            <select v-model="metric" :disabled="!capabilities?.ready || running">
              <option v-for="item in capabilities?.measures ?? []" :key="item.name" :value="item.name">
                {{ item.label }}
              </option>
            </select>
          </label>
          <label class="module-field">
            <span>按什么分组调整</span>
            <select v-model="dimension" :disabled="!capabilities?.ready || running">
              <option v-for="item in capabilities?.dimensions ?? []" :key="item.name" :value="item.name">
                {{ item.label }}
              </option>
            </select>
          </label>
          <label class="module-field">
            <span>按哪个时间字段（按月）</span>
            <select v-model="timeColumn" :disabled="!capabilities?.ready || running">
              <option v-for="item in capabilities?.time_columns ?? []" :key="item.name" :value="item.name">
                {{ item.label }}
              </option>
            </select>
          </label>
          <label class="module-field">
            <span>展示分组数</span>
            <select v-model.number="topN" :disabled="running">
              <option v-for="count in [6, 8, 10, 12]" :key="count" :value="count">{{ count }} 组</option>
            </select>
          </label>
        </div>

        <div class="scenario-rows">
          <div v-for="(row, index) in adjustments" :key="index" class="scenario-row">
            <label class="module-field">
              <span>分组{{ index + 1 }}</span>
              <input
                v-model="row.group"
                type="text"
                list="scenario-groups"
                placeholder="例如：华东"
                :disabled="running"
              />
            </label>
            <label class="module-field">
              <span>调整幅度（%）</span>
              <input
                v-model.number="row.change_pct"
                type="number"
                min="-100"
                max="500"
                step="5"
                :disabled="running"
              />
            </label>
            <button
              type="button"
              class="outline-action interactive"
              :disabled="adjustments.length <= 1 || running"
              @click="removeRow(index)"
            >
              <Trash2 :size="13" />移除
            </button>
          </div>
          <datalist id="scenario-groups">
            <option v-for="group in availableGroups" :key="group" :value="group" />
          </datalist>
          <button
            type="button"
            class="outline-action interactive scenario-add"
            :disabled="adjustments.length >= 12 || running"
            @click="addRow"
          >
            <Plus :size="13" />增加一组调整
          </button>
        </div>

        <div v-if="availableGroups.length" class="scenario-groups">
          <span>可调整分组</span>
          <button
            v-for="group in availableGroups"
            :key="group"
            type="button"
            class="scenario-group interactive"
            @click="pickGroup(group)"
          >
            {{ group }}
          </button>
        </div>

        <p v-if="error" class="module-error">{{ error }}</p>
        <div class="module-actions">
          <button
            type="button"
            class="primary-action interactive"
            :disabled="running || !ready"
            @click="simulate"
          >
            <span v-if="running" class="spinner" />
            {{ running ? "推演中" : "运行情景模拟" }}
          </button>
          <span v-if="capabilities && !capabilities.ready" class="module-hint">
            {{ capabilities.message || "当前数据源暂不支持情景推演" }}
          </span>
        </div>
      </template>
    </section>

    <template v-if="result">
      <section class="kpi-grid">
        <article class="kpi-card">
          <small>当前期总额</small>
          <strong class="num">{{ formatAmount(result.original_total) }}</strong>
          <em>{{ result.metric_label }} · {{ result.current_label }}</em>
        </article>
        <article class="kpi-card">
          <small>情景总额</small>
          <strong class="num">{{ formatAmount(result.adjusted_total) }}</strong>
          <em>按假设调整后</em>
        </article>
        <article class="kpi-card">
          <small>变动金额</small>
          <strong class="num" :class="result.delta >= 0 ? 'is-up' : 'is-down'">{{ formatSigned(result.delta) }}</strong>
          <em>情景总额 − 当前期总额</em>
        </article>
        <article class="kpi-card">
          <small>变动幅度</small>
          <strong class="num" :class="(result.delta_pct ?? 0) >= 0 ? 'is-up' : 'is-down'">{{ formatPct(result.delta_pct) }}</strong>
          <em>结论核对：{{ result.verification_status === "valid" ? "通过" : result.verification_status }}</em>
        </article>
      </section>

      <section class="panel module-panel">
        <header class="panel-heading">
          <div>
            <div class="panel-kicker">RESULT</div>
            <h2>{{ result.metric_label }} · 情景前后对比</h2>
          </div>
          <span class="module-chip">{{ result.dimension_label }} · {{ result.current_label }}</span>
        </header>
        <div class="module-table">
          <div class="module-tr is-head scenario-tr">
            <span>分组</span>
            <span>当前值</span>
            <span>调整</span>
            <span>调整后</span>
            <span>变动</span>
          </div>
          <div
            v-for="row in result.groups"
            :key="row.group"
            class="module-tr scenario-tr"
            :class="{ changed: row.change_pct !== 0 }"
          >
            <strong>{{ row.group }}</strong>
            <span class="num">{{ formatAmount(row.current_value) }}</span>
            <span class="num">{{ row.change_pct === 0 ? "—" : formatPct(row.change_pct) }}</span>
            <span class="num">{{ formatAmount(row.adjusted_value) }}</span>
            <span class="num" :class="row.delta >= 0 ? 'is-up' : 'is-down'">{{ formatSigned(row.delta) }}</span>
          </div>
        </div>
        <p class="module-hint">{{ result.note }}</p>
      </section>
    </template>
  </section>
</template>

<style scoped>
.scenario-rows { display: grid; gap: 10px; }
.scenario-row { display: grid; grid-template-columns: minmax(0, 1fr) 160px auto; gap: 10px; align-items: end; }
.scenario-row .outline-action { height: 34px; }
.scenario-add { justify-self: start; }
.scenario-groups { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.scenario-groups > span { color: var(--cb-subtle); font-size: 10.5px; }
.scenario-group { border: 1px solid var(--cb-border); border-radius: 999px; background: transparent; padding: 3px 9px; color: var(--cb-muted); font-size: 10.5px; cursor: pointer; transition: border-color .2s, color .2s; }
.scenario-group:hover { border-color: var(--cb-border-hi); color: var(--cb-cyan); }
.scenario-tr { grid-template-columns: minmax(110px, 1.4fr) repeat(4, minmax(80px, 1fr)); }
.scenario-tr.changed strong { color: var(--cb-cyan); }
@media (max-width: 720px) {
  .scenario-row { grid-template-columns: minmax(0, 1fr); }
  .scenario-tr { grid-template-columns: minmax(90px, 1.2fr) repeat(4, minmax(64px, 1fr)); gap: 6px; font-size: 10.5px; }
}
</style>
