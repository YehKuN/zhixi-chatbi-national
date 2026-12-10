<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogRoot,
  DialogTitle,
} from "reka-ui";
import { ChevronRight, Database, FileText, X } from "@lucide/vue";

import type { AnswerEvidenceSnapshot, RunArtifact } from "@/api/types";
import ArtifactViewer from "@/components/ArtifactViewer.vue";
import type { RunActivityFacts } from "@/lib/runActivity";
import {
  formatRowCount,
  queryStatusLabel,
  summarizeEvidenceTrace,
} from "@/lib/evidenceTrace";

const props = withDefaults(defineProps<{
  runId: string;
  heading?: string;
  datasourceName?: string | null;
  schemaRevision?: number | null;
  snapshot: AnswerEvidenceSnapshot | null;
  facts: RunActivityFacts | null;
  loading?: boolean;
  focusMaterial?: number | null;
}>(), {
  heading: "",
  datasourceName: null,
  schemaRevision: null,
  loading: false,
  focusMaterial: null,
});

const emit = defineEmits<{ focusConsumed: [] }>();

const open = ref(false);
const selectedMaterial = ref<number | null>(null);
const expandedArtifactId = ref<string | null>(null);

const audits = computed(() => props.facts?.sqlAudits ?? []);
const artifacts = computed(() => props.facts?.artifacts ?? []);
const summary = computed(() => summarizeEvidenceTrace(audits.value));
const orderedAudits = computed(() =>
  [...audits.value].sort((left, right) => left.attempt_no - right.attempt_no),
);
const materials = computed(() => props.snapshot?.materials ?? []);
const citedNumbers = computed(() => new Set(props.snapshot?.cited_numbers ?? []));
const hasEvidence = computed(
  () => audits.value.length > 0 || artifacts.value.length > 0 || materials.value.length > 0,
);
const tablePreview = computed(() => summary.value.tables.slice(0, 3));
const extraTableCount = computed(() => Math.max(0, summary.value.tables.length - 3));
const metaText = computed(() => {
  const parts: string[] = [];
  if (summary.value.totalQueries > 0) {
    parts.push(`${summary.value.totalQueries} 次只读查询`);
  }
  if (summary.value.totalRows > 0) {
    parts.push(`${formatRowCount(summary.value.totalRows)} 行`);
  }
  if (artifacts.value.length > 0) {
    parts.push(`${artifacts.value.length} 个产物`);
  }
  return parts.join(" · ");
});
const emptyLabel = computed(() => {
  if (props.loading && props.facts === null) return "读取中…";
  if (props.facts === null) return "证据暂不可用";
  return "未读取数据表";
});

function openDialog(): void {
  open.value = true;
}

function toggleMaterial(number: number): void {
  selectedMaterial.value = selectedMaterial.value === number ? null : number;
}

function toggleArtifact(artifact: RunArtifact): void {
  expandedArtifactId.value = expandedArtifactId.value === artifact.id ? null : artifact.id;
}

watch(
  () => props.focusMaterial,
  (value) => {
    if (value === null) return;
    selectedMaterial.value = value;
    open.value = true;
    emit("focusConsumed");
  },
  { immediate: true },
);

watch(open, (value) => {
  if (!value) {
    selectedMaterial.value = null;
    expandedArtifactId.value = null;
  }
});
</script>

<template>
  <div class="ev-trace">
    <button
      type="button"
      class="ev-summary"
      :aria-label="summary.tables.length > 0 ? `查看证据链，数据来自 ${summary.tables.map((table) => table.name).join('、')}` : '查看本次回答的证据链'"
      @click="openDialog"
    >
      <Database :size="13" />
      <span class="ev-label">数据来源</span>
      <template v-if="tablePreview.length > 0">
        <span v-for="table in tablePreview" :key="table.name" class="ev-table">{{ table.name }}</span>
        <span v-if="extraTableCount > 0" class="ev-more">+{{ extraTableCount }}</span>
      </template>
      <span v-else class="ev-empty-inline">{{ emptyLabel }}</span>
      <span v-if="metaText" class="ev-meta">{{ metaText }}</span>
      <span v-if="hasEvidence" class="ev-action">证据链<ChevronRight :size="12" /></span>
    </button>

    <DialogRoot v-model:open="open">
      <DialogPortal>
        <DialogOverlay class="ev-overlay" />
        <DialogContent class="ev-dialog">
          <header class="ev-head">
            <div>
              <DialogTitle class="ev-title">证据链</DialogTitle>
              <DialogDescription class="ev-subtitle">
                <template v-if="heading">来自「{{ heading }}」的只读查询与产物</template>
                <template v-else>本次 Run 的只读查询、产物与回答材料</template>
              </DialogDescription>
            </div>
            <DialogClose class="ev-close" aria-label="关闭证据链"><X :size="18" /></DialogClose>
          </header>

          <div class="ev-source">
            <span>数据源：{{ datasourceName || "当前数据源" }}</span>
            <span v-if="schemaRevision !== null">Schema r{{ schemaRevision }}</span>
            <span>{{ summary.totalQueries }} 次查询 · {{ formatRowCount(summary.totalRows) }} 行</span>
            <span v-if="artifacts.length">{{ artifacts.length }} 个产物</span>
          </div>

          <section class="ev-section">
            <h3>数据表</h3>
            <div v-if="summary.tables.length > 0" class="ev-table-grid">
              <div v-for="table in summary.tables" :key="table.name" class="ev-table-card">
                <strong>{{ table.name }}</strong>
                <small>
                  {{ table.queries }} 次查询 · {{ formatRowCount(table.rows) }} 行
                  <template v-if="table.unsuccessfulQueries > 0"> · {{ table.unsuccessfulQueries }} 次未成功</template>
                </small>
              </div>
            </div>
            <p v-else class="ev-empty">本次回答没有读取数据表。</p>
          </section>

          <section v-if="orderedAudits.length > 0" class="ev-section">
            <h3>查询记录</h3>
            <ol class="ev-queries">
              <li v-for="audit in orderedAudits" :key="audit.id">
                <div class="ev-query-head">
                  <strong>第 {{ audit.attempt_no + 1 }} 次</strong>
                  <span class="ev-status" :class="`is-${audit.status}`">{{ queryStatusLabel(audit.status) }}</span>
                  <span class="ev-query-tables">{{ audit.referenced_tables.join("、") || "未记录关联表" }}</span>
                  <span>{{ formatRowCount(audit.row_count) }} 行</span>
                  <span v-if="audit.elapsed_ms !== null">{{ audit.elapsed_ms }} ms</span>
                </div>
                <p v-if="audit.blocked_reason" class="ev-query-note">{{ audit.blocked_reason }}</p>
                <p v-else-if="audit.error_message" class="ev-query-note">{{ audit.error_message }}</p>
                <details v-if="audit.original_sql.trim().length > 0" class="ev-sql">
                  <summary>查看 SQL</summary>
                  <pre>{{ audit.original_sql }}</pre>
                </details>
              </li>
            </ol>
          </section>

          <section v-if="artifacts.length > 0" class="ev-section">
            <h3>结果产物</h3>
            <div class="ev-artifacts">
              <div v-for="artifact in artifacts" :key="artifact.id" class="ev-artifact">
                <button type="button" :aria-expanded="expandedArtifactId === artifact.id" @click="toggleArtifact(artifact)">
                  <FileText :size="13" />
                  <span>{{ artifact.title }}</span>
                  <em>{{ artifact.type }}</em>
                  <small>{{ expandedArtifactId === artifact.id ? "收起" : "查看" }}</small>
                </button>
                <ArtifactViewer v-if="expandedArtifactId === artifact.id" :artifact="artifact" />
              </div>
            </div>
          </section>

          <section v-if="materials.length > 0" class="ev-section">
            <h3>回答材料</h3>
            <ul class="ev-materials">
              <li v-for="material in materials" :key="material.number" :class="{ selected: selectedMaterial === material.number }">
                <button type="button" :aria-expanded="selectedMaterial === material.number" @click="toggleMaterial(material.number)">
                  <span class="ev-material-title">[{{ material.number }}] {{ material.title }}</span>
                  <span v-if="citedNumbers.has(material.number)" class="ev-cited">正文已引用</span>
                  <span v-else class="ev-uncited">未引用</span>
                </button>
                <template v-if="selectedMaterial === material.number">
                  <pre class="ev-material-content">{{ material.content }}</pre>
                  <p v-if="material.scope" class="ev-material-scope">{{ material.scope }}</p>
                  <p v-if="material.limitations && material.limitations.length > 0" class="ev-material-limit">
                    限制：{{ material.limitations.join("；") }}
                  </p>
                </template>
              </li>
            </ul>
          </section>

          <footer class="ev-foot">
            以上来自本次 Run 的只读查询审计、产物登记与回答材料；不包含模型自由生成内容。
          </footer>
        </DialogContent>
      </DialogPortal>
    </DialogRoot>
  </div>
</template>

<style scoped>
.ev-trace { margin-top: 10px; }
.ev-summary {
  display: flex;
  width: 100%;
  min-height: 34px;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--workspace-border);
  border-radius: 10px;
  background: var(--workspace-surface-inset);
  padding: 6px 10px;
  color: var(--workspace-text-muted);
  font: inherit;
  font-size: 11px;
  text-align: left;
  cursor: pointer;
  transition: border-color 0.2s ease, background 0.2s ease, color 0.2s ease;
}
.ev-summary:hover {
  border-color: var(--workspace-focus);
  background: var(--workspace-surface-subtle);
  color: var(--workspace-text);
}
.ev-summary:focus-visible { outline: 2px solid var(--workspace-focus); outline-offset: 2px; }
.ev-label { color: var(--workspace-text); font-weight: 600; }
.ev-table {
  border: 1px solid var(--workspace-border);
  border-radius: 999px;
  background: var(--workspace-surface-subtle);
  padding: 1px 7px;
  color: var(--workspace-text);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 10.5px;
}
.ev-more { color: var(--workspace-text-subtle); font-size: 10.5px; }
.ev-meta { color: var(--workspace-text-subtle); }
.ev-empty-inline { color: var(--workspace-text-subtle); }
.ev-action {
  display: inline-flex;
  align-items: center;
  gap: 1px;
  margin-left: auto;
  color: var(--workspace-focus);
  white-space: nowrap;
}

.ev-overlay { position: fixed; z-index: 80; inset: 0; background: rgb(0 0 0 / 45%); }
.ev-dialog {
  position: fixed;
  z-index: 81;
  top: 50%;
  left: 50%;
  width: min(820px, calc(100vw - 24px));
  max-height: calc(100dvh - 32px);
  overflow-y: auto;
  transform: translate(-50%, -50%);
  border: 1px solid var(--workspace-border);
  border-radius: 16px;
  background: var(--workspace-surface);
  padding: 22px 24px 18px;
  box-shadow: var(--workspace-shadow-overlay);
  color: var(--workspace-text);
  overflow-wrap: anywhere;
}
.ev-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.ev-title { margin: 0; font-size: 18px; }
.ev-subtitle { margin: 4px 0 0; color: var(--workspace-text-muted); font-size: 12px; line-height: 1.6; }
.ev-close {
  display: grid;
  width: 32px;
  height: 32px;
  flex: none;
  place-items: center;
  border: 0;
  border-radius: 50%;
  background: transparent;
  color: inherit;
  cursor: pointer;
}
.ev-close:hover { background: var(--workspace-surface-hover); }
.ev-close:focus-visible { outline: 2px solid var(--workspace-focus); outline-offset: 2px; }
.ev-source {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin-top: 14px;
  border: 1px solid var(--workspace-border);
  border-radius: 10px;
  background: var(--workspace-surface-inset);
  padding: 9px 12px;
  color: var(--workspace-text-muted);
  font-size: 11.5px;
}
.ev-section { margin-top: 20px; }
.ev-section h3 {
  margin: 0 0 9px;
  color: var(--workspace-text-subtle);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}
.ev-table-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 8px; }
.ev-table-card {
  display: grid;
  gap: 3px;
  border: 1px solid var(--workspace-border);
  border-radius: 9px;
  background: var(--workspace-surface-subtle);
  padding: 9px 11px;
}
.ev-table-card strong {
  color: var(--workspace-text);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}
.ev-table-card small { color: var(--workspace-text-muted); font-size: 10.5px; }
.ev-empty { margin: 0; color: var(--workspace-text-subtle); font-size: 12px; }
.ev-queries { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.ev-queries > li {
  border: 1px solid var(--workspace-border);
  border-radius: 9px;
  background: var(--workspace-surface-subtle);
  padding: 9px 11px;
}
.ev-query-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  color: var(--workspace-text-muted);
  font-size: 11.5px;
}
.ev-query-head strong { color: var(--workspace-text); font-size: 12px; }
.ev-query-tables { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11px; }
.ev-status {
  border-radius: 999px;
  background: var(--workspace-surface-inset);
  padding: 1px 7px;
  font-size: 10.5px;
}
.ev-status.is-succeeded { color: var(--success); }
.ev-status.is-failed, .ev-status.is-blocked, .ev-status.is-timeout { color: var(--destructive); }
.ev-status.is-running { color: var(--running); }
.ev-query-note { margin: 6px 0 0; color: var(--destructive); font-size: 11px; }
.ev-sql { margin-top: 6px; }
.ev-sql summary { color: var(--workspace-focus); font-size: 11px; cursor: pointer; }
.ev-sql pre, .ev-material-content {
  margin: 6px 0 0;
  overflow-x: auto;
  border: 1px solid var(--workspace-code-border);
  border-radius: 8px;
  background: var(--workspace-code-background);
  padding: 10px;
  color: var(--workspace-code-text);
  font-size: 11px;
  line-height: 1.6;
  white-space: pre-wrap;
}
.ev-artifacts { display: grid; gap: 8px; }
.ev-artifact > button {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 7px;
  border: 1px solid var(--workspace-border);
  border-radius: 9px;
  background: var(--workspace-surface-subtle);
  padding: 8px 11px;
  color: var(--workspace-text);
  font: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.ev-artifact > button em {
  border-radius: 999px;
  background: var(--workspace-surface-inset);
  padding: 1px 7px;
  color: var(--workspace-text-muted);
  font-size: 10px;
  font-style: normal;
}
.ev-artifact > button small { margin-left: auto; color: var(--workspace-focus); font-size: 11px; }
.ev-materials { display: grid; gap: 8px; margin: 0; padding: 0; list-style: none; }
.ev-materials > li {
  border: 1px solid var(--workspace-border);
  border-radius: 9px;
  background: var(--workspace-surface-subtle);
  padding: 8px 11px;
}
.ev-materials > li.selected { border-color: var(--workspace-focus); background: var(--workspace-surface-selected); }
.ev-materials > li > button {
  display: flex;
  width: 100%;
  align-items: center;
  gap: 8px;
  border: 0;
  background: transparent;
  padding: 0;
  color: inherit;
  font: inherit;
  font-size: 12px;
  text-align: left;
  cursor: pointer;
}
.ev-material-title { min-width: 0; overflow-wrap: anywhere; }
.ev-cited, .ev-uncited {
  margin-left: auto;
  flex: none;
  border-radius: 999px;
  padding: 1px 7px;
  font-size: 10px;
}
.ev-cited { background: var(--workspace-surface-inset); color: var(--success); }
.ev-uncited { background: var(--workspace-surface-inset); color: var(--workspace-text-subtle); }
.ev-material-scope { margin: 6px 0 0; color: var(--workspace-text-muted); font-size: 11px; line-height: 1.6; }
.ev-material-limit { margin: 4px 0 0; color: var(--warning); font-size: 11px; line-height: 1.6; }
.ev-foot { margin-top: 20px; border-top: 1px solid var(--workspace-border); padding-top: 12px; color: var(--workspace-text-subtle); font-size: 11px; }
@media (max-width: 640px) {
  .ev-dialog { padding: 16px 14px 14px; }
  .ev-table-grid { grid-template-columns: 1fr; }
  .ev-close { width: 44px; height: 44px; }
}
</style>
