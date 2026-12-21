<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { Radar, RefreshCw, Star, Stethoscope } from "@lucide/vue";

import { scanAnomalies } from "@/api/insights";
import type { AnomalyFinding, AnomalyScanResult } from "@/api/insights";
import { formatAmount, formatDateTimeText, formatPct, formatSigned } from "@/lib/insightFormat";
import { usePersonalStore } from "@/stores/personalStore";

const props = defineProps<{
  datasourceId: string | null;
  datasourceName?: string;
}>();

const emit = defineEmits<{
  (event: "diagnose", finding: AnomalyFinding): void;
}>();

const personal = usePersonalStore();
const threshold = ref(10);
const maxCombinations = ref(4);
const scanning = ref(false);
const error = ref<string | null>(null);
const result = ref<AnomalyScanResult | null>(null);

const highCount = computed(() => (result.value?.findings ?? []).filter((item) => item.severity === "high").length);

watch(
  () => props.datasourceId,
  () => {
    result.value = null;
    error.value = null;
  },
);

function favoriteKey(finding: AnomalyFinding): string {
  return `anomaly:${props.datasourceId ?? ""}:${finding.metric}:${finding.dimension}:${finding.current_label}`;
}

function isFollowed(finding: AnomalyFinding): boolean {
  return personal.isFavorite("alert", favoriteKey(finding));
}

function findingTitle(finding: AnomalyFinding): string {
  return `${finding.metric_label} × ${finding.dimension_label} ${formatPct(finding.delta_pct)}`;
}

async function scan(): Promise<void> {
  if (!props.datasourceId) return;
  const value = Number(threshold.value);
  if (!Number.isFinite(value) || value < 0.1 || value > 100) {
    error.value = "阈值需在 0.1% 到 100% 之间";
    return;
  }
  scanning.value = true;
  error.value = null;
  try {
    result.value = await scanAnomalies(props.datasourceId, value, Number(maxCombinations.value));
  } catch (caught) {
    result.value = null;
    error.value = caught instanceof Error ? caught.message : "异常扫描失败";
  } finally {
    scanning.value = false;
  }
}

async function toggleFavorite(finding: AnomalyFinding): Promise<void> {
  try {
    await personal.toggleFavorite({
      target_type: "alert",
      target_key: favoriteKey(finding),
      title: findingTitle(finding),
      subtitle: `${finding.current_label} 较 ${finding.baseline_label} · ${formatPct(finding.delta_pct)}`,
    });
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "关注失败";
  }
}

function headerLabel(finding: AnomalyFinding): string {
  return `${finding.metric_label} × ${finding.dimension_label}`;
}
</script>

<template>
  <section class="module-stack radar-panel">
    <header class="page-heading module-heading">
      <div>
        <div class="eyebrow"><i />ANOMALY RADAR</div>
        <h1>异常雷达 <span>主动扫描，先发现变化。</span></h1>
        <p>按“指标 × 维度”批量执行确定性诊断，命中显著变化就列出来；无法安全扫描的组合会说明原因，不会静默丢弃。</p>
      </div>
    </header>

    <section class="panel module-panel">
      <header class="panel-heading">
        <div>
          <div class="panel-kicker"><Radar :size="13" />SCAN SETTINGS</div>
          <h2>扫描设置</h2>
        </div>
        <span class="module-chip">{{ datasourceName || result?.datasource_name || "未选择数据源" }}</span>
      </header>
      <div v-if="!datasourceId" class="data-empty">
        <Radar :size="22" />
        <strong>还没有可扫描的数据源</strong>
        <span>先在「数据资产」接入数据并确认遮蔽字段。</span>
      </div>
      <template v-else>
        <div class="module-form">
          <label class="module-field">
            <span>变化阈值（%）</span>
            <input v-model.number="threshold" type="number" min="0.1" max="100" step="1" :disabled="scanning" />
          </label>
          <label class="module-field">
            <span>最多扫描组合数</span>
            <select v-model.number="maxCombinations" :disabled="scanning">
              <option v-for="count in [1, 2, 3, 4, 6, 9]" :key="count" :value="count">{{ count }} 组</option>
            </select>
          </label>
        </div>
        <p v-if="error" class="module-error">{{ error }}</p>
        <div class="module-actions">
          <button type="button" class="primary-action interactive" :disabled="scanning" @click="scan">
            <span v-if="scanning" class="spinner" /><RefreshCw v-else :size="14" />
            {{ scanning ? "扫描中" : "开始扫描" }}
          </button>
          <span class="module-hint">组合按“默认指标 × 前两个维度 + 其他指标 × 默认维度”生成，最多 9 组。</span>
        </div>
      </template>
    </section>

    <template v-if="result">
      <section class="kpi-grid">
        <article class="kpi-card">
          <small>扫描组合</small>
          <strong class="num">{{ result.scanned_combinations }}</strong>
          <em>阈值 ±{{ result.threshold_pct }}%</em>
        </article>
        <article class="kpi-card">
          <small>发现异常</small>
          <strong class="num" :class="result.findings.length ? 'is-down' : 'is-up'">{{ result.findings.length }}</strong>
          <em>{{ result.findings.length ? "超过阈值的变化" : "未超过阈值" }}</em>
        </article>
        <article class="kpi-card">
          <small>高严重度</small>
          <strong class="num">{{ highCount }}</strong>
          <em>变化幅度更大</em>
        </article>
        <article class="kpi-card">
          <small>跳过组合</small>
          <strong class="num">{{ result.skipped.length }}</strong>
          <em>均附跳过原因</em>
        </article>
      </section>

      <section class="panel module-panel">
        <header class="panel-heading">
          <div>
            <div class="panel-kicker">FINDINGS</div>
            <h2>异常发现</h2>
          </div>
          <span class="module-chip">扫描于 {{ formatDateTimeText(result.generated_at) }}</span>
        </header>

        <div v-if="result.findings.length === 0" class="data-empty">
          <Radar :size="21" />
          <strong>本次未发现超过阈值的显著变化</strong>
          <span>可以放宽阈值后重新扫描，或到「经营诊断」针对某个指标做详细归因。</span>
        </div>
        <ul v-else class="module-list">
          <li v-for="(finding, index) in result.findings" :key="index" class="module-item">
            <div class="module-item-head">
              <span class="pill" :class="finding.severity === 'high' ? 'is-bad' : 'is-warn'">
                {{ finding.severity === "high" ? "高严重度" : "中严重度" }}
              </span>
              <strong>{{ headerLabel(finding) }}</strong>
              <small>{{ finding.baseline_label }} → {{ finding.current_label }}</small>
            </div>
            <p>
              {{ formatAmount(finding.baseline_total) }} → {{ formatAmount(finding.current_total) }}，
              变化 <strong :class="finding.delta >= 0 ? 'is-up' : 'is-down'">{{ formatPct(finding.delta_pct) }}（{{ formatSigned(finding.delta) }}）</strong>
            </p>
            <p>{{ finding.narrative }}</p>
            <p v-if="finding.driver" class="radar-driver">
              主要变动来源：{{ finding.driver }}
              <template v-if="finding.driver_delta !== null">（{{ formatSigned(finding.driver_delta) }}）</template>
            </p>
            <div class="module-actions">
              <button type="button" class="outline-action interactive" @click="emit('diagnose', finding)">
                <Stethoscope :size="13" />用诊断解释
              </button>
              <button
                type="button"
                class="outline-action interactive"
                :class="{ 'is-followed': isFollowed(finding) }"
                @click="toggleFavorite(finding)"
              >
                <Star :size="13" />{{ isFollowed(finding) ? "已关注" : "关注" }}
              </button>
            </div>
          </li>
        </ul>
      </section>

      <section v-if="result.skipped.length" class="panel module-panel">
        <header class="panel-heading">
          <div>
            <div class="panel-kicker">SKIPPED</div>
            <h2>未扫描组合与原因</h2>
          </div>
        </header>
        <ul class="radar-skipped">
          <li v-for="item in result.skipped" :key="item">{{ item }}</li>
        </ul>
      </section>
    </template>
  </section>
</template>

<style scoped>
.radar-driver { color: var(--cb-muted); font-size: 11.5px; }
.outline-action.is-followed { border-color: color-mix(in srgb, var(--cb-amber) 42%, transparent); color: var(--cb-amber); }
.radar-skipped { display: grid; gap: 6px; margin: 0; padding-left: 18px; color: var(--cb-muted); font-size: 11.5px; line-height: 1.6; }
</style>
