import { createApp, defineComponent, nextTick } from "vue";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AnswerEvidenceSnapshot, RunArtifact, SqlAudit } from "@/api/types";

vi.mock("./ArtifactViewer.vue", () => ({
  default: defineComponent({
    props: ["artifact"],
    template: '<div data-testid="artifact-detail">{{ artifact.title }}</div>',
  }),
}));

import AnswerEvidenceTrace from "./AnswerEvidenceTrace.vue";

function audit(overrides: Partial<SqlAudit>): SqlAudit {
  return {
    id: "audit_1",
    run_id: "run_1",
    tool_call_id: null,
    datasource_id: "ds_1",
    datasource_deleted: false,
    schema_revision: 1,
    attempt_no: 0,
    repaired_from_id: null,
    original_sql: "select month, count(*) from dataset group by month",
    normalized_sql: null,
    status: "succeeded",
    statement_type: "SELECT",
    referenced_tables: ["dataset"],
    blocked_reason_code: null,
    blocked_reason: null,
    artifact_id: "artifact_1",
    row_count: 288,
    elapsed_ms: 14,
    error_code: null,
    error_message: null,
    created_at: "2026-12-10T00:00:00Z",
    updated_at: "2026-12-10T00:00:00Z",
    ...overrides,
  };
}

const snapshot: AnswerEvidenceSnapshot = {
  version: 1,
  materials: [{
    number: 1,
    kind: "query_result",
    title: "6 月购买转化率",
    content: "转化率 10.85%",
    scope: "当前数据源",
    sources: [{ kind: "audit", ref_id: "audit_1", label: "查询审计", schema_revision: 1, graph_version: null }],
  }],
  cited_numbers: [1],
  invalid_numbers: [],
};

function mountTrace(props: Record<string, unknown>) {
  const host = document.createElement("div");
  document.body.append(host);
  const app = createApp(AnswerEvidenceTrace, {
    runId: "run_1",
    snapshot,
    facts: {
      run: null,
      events: [],
      toolCalls: [],
      sqlAudits: [audit({})],
      artifacts: [{ id: "artifact_1", title: "查询结果", type: "table" } as RunArtifact],
    },
    datasourceName: "在线商店",
    schemaRevision: 1,
    ...props,
  });
  app.mount(host);
  return { app, host };
}

async function clickButton(text: string): Promise<void> {
  const button = [...document.body.querySelectorAll("button")]
    .find((item) => item.textContent?.includes(text));
  expect(button).toBeDefined();
  button?.click();
  await nextTick();
}

describe("AnswerEvidenceTrace", () => {
  afterEach(() => document.body.replaceChildren());

  it("回答下方直接显示来源表，点开抽屉展示查询与材料", async () => {
    const { app } = mountTrace({});
    await nextTick();

    expect(document.body.textContent).toContain("数据来源");
    expect(document.body.textContent).toContain("dataset");
    expect(document.body.textContent).toContain("1 次只读查询");

    await clickButton("数据来源");
    expect(document.body.textContent).toContain("数据表");
    expect(document.body.textContent).toContain("查询记录");
    expect(document.body.textContent).toContain("第 1 次");
    expect(document.body.textContent).toContain("288 行");
    expect(document.body.textContent).toContain("查看 SQL");
    expect(document.body.textContent).toContain("[1] 6 月购买转化率");
    expect(document.body.textContent).toContain("正文已引用");
    app.unmount();
  });

  it("证据加载失败时降级为暂不可用", async () => {
    const { app } = mountTrace({ facts: null });
    await nextTick();
    expect(document.body.textContent).toContain("证据暂不可用");
    app.unmount();
  });

  it("没有读取数据表时明确提示", async () => {
    const { app } = mountTrace({
      facts: { run: null, events: [], toolCalls: [], sqlAudits: [], artifacts: [] },
    });
    await nextTick();
    expect(document.body.textContent).toContain("未读取数据表");
    app.unmount();
  });

  it("正文引用角标可直接打开对应材料", async () => {
    const { app } = mountTrace({ focusMaterial: 1 });
    await nextTick();
    expect(document.body.textContent).toContain("转化率 10.85%");
    app.unmount();
  });

  it("产物可以展开预览", async () => {
    const { app } = mountTrace({});
    await nextTick();
    await clickButton("数据来源");
    await clickButton("查询结果");
    expect(document.body.querySelector('[data-testid="artifact-detail"]')?.textContent).toBe("查询结果");
    app.unmount();
  });
});
