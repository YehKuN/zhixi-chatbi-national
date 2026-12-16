<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ArrowUpRight, CircleHelp, Search } from "@lucide/vue";

import { HELP_ENTRIES, findHelpEntry, searchHelp } from "@/lib/helpContent";

const route = useRoute();
const router = useRouter();
const keyword = ref("");
const current = computed(() => findHelpEntry(route.fullPath));
const activeModule = ref(current.value.module);
const filtered = computed(() => searchHelp(keyword.value));
const entry = computed(
  () => filtered.value.find((item) => item.module === activeModule.value) ?? filtered.value[0] ?? current.value,
);

function openModule(path: string): void {
  void router.push(path);
}
</script>

<template>
  <section class="help-page">
    <header class="help-head">
      <div>
        <p class="help-eyebrow"><CircleHelp :size="14" />帮助中心</p>
        <h1>卡在哪一步，就从这里看</h1>
        <p class="help-sub">按模块整理能做什么、可以从哪问起、以及常见的坑。</p>
      </div>
      <label class="help-search">
        <Search :size="15" />
        <input v-model="keyword" type="search" placeholder="搜索功能、示例问题或字段名" aria-label="搜索帮助" />
      </label>
    </header>

    <div class="help-layout">
      <nav class="help-nav" aria-label="帮助模块">
        <button
          v-for="item in filtered"
          :key="item.module"
          type="button"
          class="help-nav-item"
          :class="{ active: item.module === entry.module }"
          @click="activeModule = item.module"
        >
          {{ item.module }}
        </button>
        <p v-if="filtered.length === 0" class="help-nav-empty">没有匹配的条目</p>
      </nav>

      <article class="help-panel">
        <header class="help-panel-head">
          <h2>{{ entry.module }}</h2>
          <button type="button" class="help-open" @click="openModule(entry.path)">
            打开模块<ArrowUpRight :size="13" />
          </button>
        </header>
        <p class="help-summary">{{ entry.summary }}</p>

        <section class="help-block">
          <h3>可以做什么</h3>
          <ul>
            <li v-for="task in entry.tasks" :key="task">{{ task }}</li>
          </ul>
        </section>

        <section class="help-block">
          <h3>可以这样问</h3>
          <ul class="help-samples">
            <li v-for="sample in entry.samples" :key="sample">「{{ sample }}」</li>
          </ul>
        </section>

        <section class="help-block">
          <h3>容易踩的坑</h3>
          <ul class="help-pitfalls">
            <li v-for="pitfall in entry.pitfalls" :key="pitfall">{{ pitfall }}</li>
          </ul>
        </section>
      </article>
    </div>

    <footer class="help-foot">
      共 {{ HELP_ENTRIES.length }} 个模块 · 内容随版本手动维护
    </footer>
  </section>
</template>

<style scoped>
.help-page {
  --hp-ink: #e5effc;
  --hp-ink-strong: #f0f7ff;
  --hp-muted: #8598b3;
  --hp-subtle: #60738e;
  --hp-accent: #53d6ff;
  --hp-accent-soft: #8de6ff;
  --hp-accent-ink: #b7efff;
  --hp-panel: linear-gradient(143deg, rgba(13, 28, 47, .92), rgba(9, 22, 39, .91));
  --hp-surface: rgba(8, 22, 39, .62);
  --hp-border: rgba(104, 157, 204, .16);
  --hp-border-hi: rgba(101, 193, 238, .32);
  --hp-btn-bg: rgba(17, 38, 60, .5);
  --hp-btn-border: rgba(107, 157, 195, .2);
  --hp-btn-ink: #9bb1c9;
  --hp-hover: rgba(54, 108, 151, .16);
  --hp-nav-active-bg: linear-gradient(100deg, rgba(33, 138, 183, .2), rgba(74, 100, 191, .1));
  --hp-nav-active-ink: #b7efff;
  --hp-nav-active-bar: #50d4ff;
  --hp-shadow: 0 10px 30px rgba(0, 7, 16, .16), inset 0 1px rgba(198, 226, 255, .022);
  --hp-focus: 0 0 0 3px rgba(83, 214, 255, .14);
  display: grid;
  min-height: calc(100dvh - 48px);
  align-content: start;
  gap: 18px;
  padding: 28px max(24px, calc((100% - 1180px) / 2)) 44px;
  color: var(--hp-ink);
  font-family: "Manrope", "Noto Sans SC", Inter, system-ui, sans-serif;
  background:
    radial-gradient(ellipse at 79% 10%, rgba(27, 73, 119, .2), transparent 32%),
    radial-gradient(ellipse at 33% 88%, rgba(44, 79, 139, .14), transparent 34%),
    linear-gradient(rgba(120, 169, 210, .022) 1px, transparent 1px),
    linear-gradient(90deg, rgba(120, 169, 210, .022) 1px, transparent 1px),
    linear-gradient(136deg, #07111f 0%, #081526 50%, #071221 100%);
  background-size: auto, auto, 54px 54px, 54px 54px, auto;
}
html[data-theme="light"] .help-page {
  --hp-ink: #172454;
  --hp-ink-strong: #172454;
  --hp-muted: #5f6d92;
  --hp-subtle: #8794b5;
  --hp-accent: #2f7df6;
  --hp-accent-soft: #2f55c7;
  --hp-accent-ink: #2f55c7;
  --hp-panel: rgba(255, 255, 255, .86);
  --hp-surface: rgba(255, 255, 255, .9);
  --hp-border: #dfe7f7;
  --hp-border-hi: #c7d5f2;
  --hp-btn-bg: rgba(255, 255, 255, .8);
  --hp-btn-border: #dfe7f7;
  --hp-btn-ink: #5f6d92;
  --hp-hover: rgba(23, 36, 84, .05);
  --hp-nav-active-bg: linear-gradient(100deg, rgba(47, 125, 246, .12), rgba(91, 107, 239, .1));
  --hp-nav-active-ink: #2f55c7;
  --hp-nav-active-bar: #5b6bef;
  --hp-shadow: 0 10px 28px rgba(23, 36, 84, .06), inset 0 1px rgba(255, 255, 255, .7);
  --hp-focus: 0 0 0 3px rgba(47, 125, 246, .14);
  background:
    radial-gradient(ellipse at 18% 12%, rgba(255, 255, 255, .95), transparent 46%),
    radial-gradient(ellipse at 82% 78%, rgba(214, 228, 255, .9), transparent 52%),
    linear-gradient(rgba(70, 110, 190, .045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(70, 110, 190, .045) 1px, transparent 1px),
    linear-gradient(128deg, #eaf5ff 0%, #eef2ff 44%, #f4f0ff 100%);
  background-size: auto, auto, 54px 54px, 54px 54px, auto;
}
.help-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 18px; flex-wrap: wrap; }
.help-eyebrow { display: inline-flex; align-items: center; gap: 6px; margin: 0 0 8px; color: var(--hp-accent); font-size: 11.5px; letter-spacing: .04em; }
.help-head h1 { margin: 0; color: var(--hp-ink-strong); font-size: clamp(21px, 2.1vw, 26px); font-weight: 650; letter-spacing: -.6px; }
.help-sub { margin: 7px 0 0; color: var(--hp-muted); font-size: 12.5px; }
.help-search { display: inline-flex; align-items: center; gap: 7px; border: 1px solid var(--hp-border); border-radius: 9px; background: var(--hp-surface); padding: 8px 12px; min-width: 270px; color: var(--hp-muted); transition: border-color .2s, box-shadow .2s; }
.help-search:focus-within { border-color: var(--hp-border-hi); box-shadow: var(--hp-focus); }
.help-search input { flex: 1; border: 0; outline: none; background: transparent; color: var(--hp-ink); font: inherit; font-size: 12.5px; }
.help-search input::placeholder { color: var(--hp-subtle); }
.help-layout { display: grid; grid-template-columns: 210px minmax(0, 1fr); gap: 16px; align-items: start; }
.help-nav { display: grid; gap: 4px; border: 1px solid var(--hp-border); border-radius: 10px; background: var(--hp-panel); box-shadow: var(--hp-shadow); padding: 8px; }
.help-nav-item { border: 1px solid transparent; border-radius: 8px; background: transparent; padding: 9px 11px; color: var(--hp-muted); font: inherit; font-size: 12.5px; text-align: left; cursor: pointer; transition: color .2s, background .2s, border-color .2s; }
.help-nav-item:hover { background: var(--hp-hover); color: var(--hp-ink-strong); }
.help-nav-item.active { border-color: color-mix(in srgb, var(--hp-accent) 24%, transparent); background: var(--hp-nav-active-bg); color: var(--hp-nav-active-ink); font-weight: 600; box-shadow: inset 2px 0 var(--hp-nav-active-bar); }
.help-nav-empty { margin: 0; padding: 10px; color: var(--hp-muted); font-size: 12px; }
.help-panel { display: grid; gap: 14px; border: 1px solid var(--hp-border); border-radius: 10px; background: var(--hp-panel); box-shadow: var(--hp-shadow); padding: 20px 22px; }
.help-panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.help-panel-head h2 { margin: 0; color: var(--hp-ink-strong); font-size: 16px; font-weight: 600; }
.help-open { display: inline-flex; align-items: center; gap: 5px; height: 29px; border: 1px solid var(--hp-btn-border); border-radius: 7px; background: var(--hp-btn-bg); padding: 0 10px; color: var(--hp-btn-ink); font: inherit; font-size: 11.5px; cursor: pointer; transition: border-color .2s, color .2s; }
.help-open:hover { border-color: var(--hp-border-hi); color: var(--hp-accent-ink); }
.help-summary { margin: 0; color: var(--hp-muted); font-size: 13px; line-height: 1.7; }
.help-block { border-top: 1px dashed var(--hp-border); padding-top: 13px; }
.help-block h3 { margin: 0 0 8px; color: var(--hp-ink-strong); font-size: 12.5px; font-weight: 600; }
.help-block ul { margin: 0; padding-left: 18px; display: grid; gap: 6px; color: var(--hp-ink); font-size: 12.5px; line-height: 1.65; }
.help-samples li { color: var(--hp-accent-soft); }
.help-pitfalls li { color: var(--hp-muted); }
.help-foot { color: var(--hp-subtle); font-size: 11px; text-align: right; }
@media (max-width: 860px) {
  .help-layout { grid-template-columns: minmax(0, 1fr); }
  .help-nav { display: flex; overflow-x: auto; }
  .help-nav-item { flex: none; }
}
</style>
