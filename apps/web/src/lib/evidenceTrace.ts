import type { SqlAudit } from "@/api/types";

export interface EvidenceTableSummary {
  name: string;
  queries: number;
  rows: number;
  unsuccessfulQueries: number;
}

export interface EvidenceTraceSummary {
  tables: EvidenceTableSummary[];
  totalQueries: number;
  successfulQueries: number;
  unsuccessfulQueries: number;
  totalRows: number;
}

const QUERY_STATUS_LABELS: Record<string, string> = {
  succeeded: "成功",
  blocked: "已拦截",
  timeout: "超时",
  failed: "失败",
  running: "执行中",
};

export function queryStatusLabel(status: string): string {
  return QUERY_STATUS_LABELS[status] ?? status;
}

export function isAuditSuccessful(audit: Pick<SqlAudit, "status">): boolean {
  return audit.status === "succeeded";
}

/** 把一次 Run 的 SQL 审计聚合成“表 → 查询次数 / 返回行数”的稳定摘要。 */
export function summarizeEvidenceTrace(
  audits: readonly SqlAudit[],
): EvidenceTraceSummary {
  let successfulQueries = 0;
  let totalRows = 0;
  const tables = new Map<string, EvidenceTableSummary>();

  for (const audit of audits) {
    const success = isAuditSuccessful(audit);
    if (success) {
      successfulQueries += 1;
      totalRows += audit.row_count ?? 0;
    }
    for (const rawName of audit.referenced_tables) {
      const name = rawName.trim();
      if (name.length === 0) continue;
      const current = tables.get(name) ?? {
        name,
        queries: 0,
        rows: 0,
        unsuccessfulQueries: 0,
      };
      current.queries += 1;
      if (success) current.rows += audit.row_count ?? 0;
      else current.unsuccessfulQueries += 1;
      tables.set(name, current);
    }
  }

  return {
    tables: [...tables.values()].sort(
      (left, right) => right.queries - left.queries || left.name.localeCompare(right.name),
    ),
    totalQueries: audits.length,
    successfulQueries,
    unsuccessfulQueries: audits.length - successfulQueries,
    totalRows,
  };
}

export function formatRowCount(value: number | null | undefined): string {
  return value === null || value === undefined
    ? "未记录"
    : value.toLocaleString("zh-CN");
}
