/** 情景模拟、异常雷达与指标口径：复用经营诊断与统一语义内核的确定性接口。 */
import { requestJson } from "./client";

export interface WhatIfAdjustment {
  group: string;
  change_pct: number;
}

export interface WhatIfRequest {
  metric: string;
  dimension: string;
  time_column: string;
  adjustments: WhatIfAdjustment[];
  top_n?: number;
}

export interface WhatIfGroup {
  group: string;
  current_value: number;
  change_pct: number;
  adjusted_value: number;
  delta: number;
}

export interface WhatIfResult {
  datasource_id: string;
  datasource_name: string;
  metric: string;
  metric_label: string;
  dimension: string;
  dimension_label: string;
  current_label: string;
  original_total: number;
  adjusted_total: number;
  delta: number;
  delta_pct: number | null;
  groups: WhatIfGroup[];
  verification_status: "valid" | "invalid" | "insufficient";
  recipe_hash: string;
  note: string;
  generated_at: string;
}

export interface AnomalyFinding {
  metric: string;
  metric_label: string;
  dimension: string;
  dimension_label: string;
  time_column: string;
  current_label: string;
  baseline_label: string;
  current_total: number;
  baseline_total: number;
  delta: number;
  delta_pct: number;
  severity: "high" | "medium";
  driver: string | null;
  driver_delta: number | null;
  narrative: string;
  verification_status: "valid" | "invalid" | "insufficient";
  recipe_hash: string;
}

export interface AnomalyScanResult {
  datasource_id: string;
  datasource_name: string;
  schema_revision: number;
  threshold_pct: number;
  scanned_combinations: number;
  skipped: string[];
  findings: AnomalyFinding[];
  generated_at: string;
}

export interface SemanticMetricExplanation {
  id: string;
  name: string;
  definition: string;
  formula: string;
  format: "number" | "currency" | "percent" | "integer";
  decimals: number;
  unit: string | null;
  owner: string | null;
}

export interface SemanticDimensionExplanation {
  id: string;
  name: string;
  type: "categorical" | "time" | "numeric" | "boolean";
  format: "text" | "date" | "month" | "integer" | "year";
}

export interface SemanticCatalog {
  catalog_id: string;
  name: string;
  version: number;
  model_table: string;
  time_dimension: string | null;
  metrics: SemanticMetricExplanation[];
  dimensions: SemanticDimensionExplanation[];
}

export function runWhatIf(datasourceId: string, payload: WhatIfRequest): Promise<WhatIfResult> {
  return requestJson<WhatIfResult>(`/datasources/${encodeURIComponent(datasourceId)}/what-if`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function scanAnomalies(
  datasourceId: string,
  thresholdPct: number,
  maxCombinations = 4,
): Promise<AnomalyScanResult> {
  return requestJson<AnomalyScanResult>(
    `/datasources/${encodeURIComponent(datasourceId)}/anomaly/scan`,
    {
      method: "POST",
      body: JSON.stringify({
        threshold_pct: thresholdPct,
        max_combinations: maxCombinations,
      }),
    },
  );
}

export function getSemanticCatalog(datasourceId: string): Promise<SemanticCatalog> {
  return requestJson<SemanticCatalog>(
    `/datasources/${encodeURIComponent(datasourceId)}/semantic/catalog`,
  );
}
