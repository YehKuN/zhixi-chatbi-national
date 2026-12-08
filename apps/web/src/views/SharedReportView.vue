<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";

import { getSharedReport } from "@/api/reports";
import type { SharedReport } from "@/api/types";
import RichMarkdown from "@/components/RichMarkdown.vue";

const route = useRoute();
const report = ref<SharedReport | null>(null);
const error = ref<string | null>(null);
const loading = ref(true);

onMounted(async () => {
  const token = typeof route.params.token === "string" ? route.params.token : "";
  if (!token) {
    error.value = "分享链接无效";
    loading.value = false;
    return;
  }
  try {
    report.value = await getSharedReport(token);
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "报告不存在或分享已失效";
  } finally {
    loading.value = false;
  }
});

function formatTime(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString("zh-CN", { hour12: false });
}
</script>

<template>
  <main class="share-page">
    <header class="share-head">
      <span class="share-brand">智析 ChatBI</span>
      <span class="share-tag">只读分享 · 数据证据可追溯</span>
    </header>
    <p v-if="loading" class="share-state">正在读取报告…</p>
    <p v-else-if="error !== null" class="share-state error">{{ error }}</p>
    <article v-else-if="report !== null" class="share-card">
      <h1>{{ report.title }}</h1>
      <p class="share-meta">生成时间：{{ formatTime(report.created_at) }} · 由智析 ChatBI 生成</p>
      <RichMarkdown :content="report.content_md" :evidence-snapshot="report.evidence" answer />
      <footer class="share-foot">本页为报告快照，数值口径以生成时的数据源与分析证据为准。</footer>
    </article>
  </main>
</template>

<style scoped>
.share-page {
  min-height: 100vh;
  background: linear-gradient(160deg, #eef4ff 0%, #f7f9ff 45%, #f2f0ff 100%);
  padding: 36px 18px 60px;
  color: #2a3448;
}
.share-head {
  display: flex;
  max-width: 860px;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 0 auto 22px;
}
.share-brand { color: #3d4fd8; font-size: 16px; font-weight: 700; letter-spacing: 0.4px; }
.share-tag { color: #6b778c; font-size: 12px; }
.share-state {
  max-width: 860px;
  margin: 60px auto;
  color: #6b778c;
  font-size: 14px;
  text-align: center;
}
.share-state.error { color: #b25454; }
.share-card {
  max-width: 860px;
  margin: 0 auto;
  border: 1px solid rgba(255, 255, 255, 0.9);
  border-radius: 20px;
  background: rgba(255, 255, 255, 0.92);
  padding: 36px 40px 30px;
  box-shadow: 0 24px 60px rgba(31, 47, 74, 0.1);
}
.share-card h1 { margin: 0 0 8px; font-size: 24px; line-height: 1.4; }
.share-meta { margin: 0 0 22px; color: #8a95a8; font-size: 12.5px; }
.share-foot {
  margin-top: 28px;
  border-top: 1px solid rgba(31, 47, 74, 0.08);
  padding-top: 14px;
  color: #93a0b4;
  font-size: 12px;
}
@media (max-width: 640px) {
  .share-card { padding: 22px 18px 20px; }
  .share-head { flex-direction: column; align-items: flex-start; gap: 4px; }
}
</style>
