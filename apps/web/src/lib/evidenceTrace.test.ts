import { describe, expect, it } from "vitest";

import type { SqlAudit } from "@/api/types";

import {
  formatRowCount,
  isAuditSuccessful,
  queryStatusLabel,
  summarizeEvidenceTrace,
} from "./evidenceTrace";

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
    original_sql: "select 1",
    normalized_sql: null,
    status: "succeeded",
    statement_type: "SELECT",
    referenced_tables: [],
    blocked_reason_code: null,
    blocked_reason: null,
    artifact_id: null,
    row_count: 10,
    elapsed_ms: 12,
    error_code: null,
    error_message: null,
    created_at: "2026-12-10T00:00:00Z",
    updated_at: "2026-12-10T00:00:00Z",
    ...overrides,
  };
}

describe("summarizeEvidenceTrace", () => {
  it("聚合多张表的查询次数与成功查询行数", () => {
    const summary = summarizeEvidenceTrace([
      audit({ id: "a1", referenced_tables: ["dataset"], row_count: 288 }),
      audit({ id: "a2", referenced_tables: ["dataset", "customers"], row_count: 12 }),
      audit({
        id: "a3",
        status: "failed",
        referenced_tables: ["dataset"],
        row_count: null,
      }),
    ]);

    expect(summary.totalQueries).toBe(3);
    expect(summary.successfulQueries).toBe(2);
    expect(summary.unsuccessfulQueries).toBe(1);
    expect(summary.totalRows).toBe(300);
    expect(summary.tables).toEqual([
      { name: "dataset", queries: 3, rows: 300, unsuccessfulQueries: 1 },
      { name: "customers", queries: 1, rows: 12, unsuccessfulQueries: 0 },
    ]);
  });

  it("忽略空白表名并保持确定顺序", () => {
    const summary = summarizeEvidenceTrace([
      audit({ id: "a1", referenced_tables: ["  ", "beta"] }),
      audit({ id: "a2", referenced_tables: ["alpha"] }),
    ]);

    expect(summary.tables.map((table) => table.name)).toEqual(["alpha", "beta"]);
  });

  it("无审计时返回空摘要", () => {
    expect(summarizeEvidenceTrace([])).toEqual({
      tables: [],
      totalQueries: 0,
      successfulQueries: 0,
      unsuccessfulQueries: 0,
      totalRows: 0,
    });
  });
});

describe("证据状态文案", () => {
  it("把已知查询状态映射为中文", () => {
    expect(queryStatusLabel("succeeded")).toBe("成功");
    expect(queryStatusLabel("blocked")).toBe("已拦截");
    expect(queryStatusLabel("unknown")).toBe("unknown");
  });

  it("只把 succeeded 视为成功", () => {
    expect(isAuditSuccessful({ status: "succeeded" })).toBe(true);
    expect(isAuditSuccessful({ status: "running" })).toBe(false);
  });

  it("格式化行数并保留未记录状态", () => {
    expect(formatRowCount(12345)).toBe("12,345");
    expect(formatRowCount(null)).toBe("未记录");
  });
});
