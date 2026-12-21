<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { BookOpen, MessageSquareText, RefreshCw } from "@lucide/vue";
import { useRouter } from "vue-router";

import { getSemanticCatalog } from "@/api/insights";
import type { SemanticCatalog, SemanticMetricExplanation } from "@/api/insights";

const props = defineProps<{
  datasourceId: string | null;
  datasourceName?: string;
}>();

const router = useRouter();
const catalog = ref<SemanticCatalog | null>(null);
const loading = ref(false);
const error = ref<string | null>(null);

const formatLabels: Record<string, string> = {
  number: "数值",
  currency: "金额",
  percent: "百分比",
  integer: "整数",
};
const dimensionTypeLabels: Record<string, string> = {
  categorical: "分类",
  time: "时间",
  numeric: "数值",
  boolean: "布尔",
};

const timeDimensionName = computed(() => {
  const current = catalog.value;
  if (!current || !current.time_dimension) return null;
  return current.dimensions.find((item) => item.id === current.time_dimension)?.name ?? current.time_dimension;
});

async function load(): Promise<void> {
  error.value = null;
  catalog.value = null;
  if (props.datasourceId === null) return;
  loading.value = true;
  try {
    catalog.value = await getSemanticCatalog(props.datasourceId);
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "语义目录读取失败";
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.datasourceId,
  () => {
    void load();
  },
  { immediate: true },
);

function askWithMetric(metric: SemanticMetricExplanation): void {
  if (!props.datasourceId) return;
  void router.push({
    path: "/ask",
    query: {
      workspace: props.datasourceId,
      q: `用「${metric.name}」指标分析当前数据`,
    },
  });
}
</script>

<template>
  <section class="module-stack metrics-panel">
    <header class="page-heading module-heading">
      <div>
        <div class="eyebrow"><i />METRIC DEFINITIONS</div>
        <h1>指标口径 <span>先对齐口径，再谈数字。</span></h1>
        <p>展示当前数据源匹配到的认证语义目录：每个指标的公式、定义与可用维度；问数与诊断共用同一套口径。</p>
      </div>
      <div class="heading-actions">
        <button type="button" class="outline-action interactive" :disabled="loading || !datasourceId" @click="load">
          <RefreshCw :size="14" />重新读取
        </button>
      </div>
    </header>

    <section v-if="!datasourceId" class="panel module-panel">
      <div class="data-empty">
        <BookOpen :size="22" />
        <strong>还没有可查看口径的数据源</strong>
        <span>先在「数据资产」接入数据并确认遮蔽字段。</span>
      </div>
    </section>

    <section v-else-if="loading" class="panel module-panel">
      <div class="data-empty">
        <RefreshCw :size="20" />
        <strong>正在读取认证语义目录…</strong>
      </div>
    </section>

    <section v-else-if="error" class="panel module-panel">
      <div class="data-empty">
        <BookOpen :size="22" />
        <strong>当前数据源尚未匹配到认证口径目录</strong>
        <span>{{ datasourceName || "该数据源" }} 的字段结构不在已认证目录中。可以继续使用智能问数与经营诊断，或请管理员补充数据源描述后再试。</span>
      </div>
    </section>

    <template v-else-if="catalog">
      <section class="panel module-panel">
        <header class="panel-heading">
          <div>
            <div class="panel-kicker"><BookOpen :size="13" />CATALOG</div>
            <h2>{{ catalog.name }} <span>· v{{ catalog.version }}</span></h2>
          </div>
          <div class="mc-chips">
            <span class="module-chip">物理表 {{ catalog.model_table }}</span>
            <span v-if="timeDimensionName" class="module-chip">时间维度 {{ timeDimensionName }}</span>
            <span class="module-chip">{{ catalog.metrics.length }} 个指标 · {{ catalog.dimensions.length }} 个维度</span>
          </div>
        </header>

        <ul class="module-list">
          <li v-for="metric in catalog.metrics" :key="metric.id" class="module-item">
            <div class="module-item-head">
              <strong>{{ metric.name }}</strong>
              <span class="module-chip">{{ metric.id }}</span>
              <span class="pill is-info">{{ formatLabels[metric.format] ?? metric.format }}</span>
              <span v-if="metric.unit" class="module-chip">单位 {{ metric.unit }}</span>
              <span v-if="metric.owner" class="module-chip">负责人 {{ metric.owner }}</span>
            </div>
            <p v-if="metric.definition">{{ metric.definition }}</p>
            <pre class="mc-formula">{{ metric.formula }}</pre>
            <div class="module-actions">
              <button type="button" class="outline-action interactive" @click="askWithMetric(metric)">
                <MessageSquareText :size="13" />用这个指标问数
              </button>
            </div>
          </li>
        </ul>
      </section>

      <section class="panel module-panel">
        <header class="panel-heading">
          <div>
            <div class="panel-kicker">DIMENSIONS</div>
            <h2>可用维度</h2>
          </div>
          <span class="module-chip">共 {{ catalog.dimensions.length }} 个</span>
        </header>
        <div class="mc-dimensions">
          <span v-for="dimension in catalog.dimensions" :key="dimension.id" class="mc-dimension">
            <strong>{{ dimension.name }}</strong>
            <small>{{ dimensionTypeLabels[dimension.type] ?? dimension.type }} · {{ dimension.id }}</small>
          </span>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.mc-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.mc-formula { margin: 0; overflow-x: auto; border: 1px solid var(--cb-border); border-radius: 8px; background: color-mix(in srgb, var(--cb-bg) 55%, transparent); padding: 9px 11px; color: var(--cb-text); font-family: "DM Mono", "Noto Sans SC", monospace; font-size: 11px; line-height: 1.6; white-space: pre-wrap; word-break: break-word; }
.mc-dimensions { display: flex; flex-wrap: wrap; gap: 8px; }
.mc-dimension { display: grid; gap: 2px; border: 1px solid var(--cb-border); border-radius: 9px; background: var(--cb-panel-hi); padding: 8px 11px; min-width: 128px; }
.mc-dimension strong { color: var(--cb-text); font-size: 11.5px; font-weight: 600; }
.mc-dimension small { color: var(--cb-subtle); font-size: 10px; }
</style>
