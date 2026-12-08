"""统一语义内核的公共契约：指标、维度、逻辑模型、MQL 与查询结果。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SemanticId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")]
MetricFormat = Literal["number", "currency", "percent", "integer"]
DimensionType = Literal["categorical", "time", "numeric", "boolean"]
DimensionFormat = Literal["text", "date", "month", "integer", "year"]


class SemanticModel(BaseModel):
    """语义契约统一禁止未知字段，避免模型或 YAML 注入隐性行为。"""

    model_config = ConfigDict(extra="forbid", frozen=True)


class MetricDefinition(SemanticModel):
    """一个已认证指标；formula 只允许受限聚合表达式。"""

    id: SemanticId
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1_000)
    synonyms: list[str] = Field(default_factory=list, max_length=30)
    formula: str = Field(min_length=1, max_length=2_000)
    kind: Literal["additive", "ratio", "average"] = "additive"
    format: MetricFormat = "number"
    unit: str | None = Field(default=None, max_length=20)
    decimals: int = Field(default=2, ge=0, le=6)
    dimensions: list[SemanticId] = Field(default_factory=list, max_length=50)
    table: str | None = Field(default=None, max_length=120)
    certified: bool = True
    owner: str | None = Field(default=None, max_length=100)
    version: int = Field(default=1, ge=1)

    @field_validator("synonyms")
    @classmethod
    def _clean_synonyms(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = item.strip()
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned


class DimensionDefinition(SemanticModel):
    """可分组维度；column 与 expression 必须二选一。"""

    id: SemanticId
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=1_000)
    synonyms: list[str] = Field(default_factory=list, max_length=30)
    column: str | None = Field(default=None, max_length=120)
    expression: str | None = Field(default=None, max_length=2_000)
    table: str | None = Field(default=None, max_length=120)
    type: DimensionType = "categorical"
    format: DimensionFormat = "text"
    values: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _validate_source(self) -> DimensionDefinition:
        if bool(self.column) == bool(self.expression):
            raise ValueError("dimension requires exactly one of column or expression")
        if self.type == "time" and self.format == "text":
            raise ValueError("time dimension requires date/month/integer/year format")
        if self.type != "time" and self.format != "text":
            raise ValueError("non-time dimension cannot declare a time format")
        return self

    @field_validator("synonyms")
    @classmethod
    def _clean_synonyms(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            text = item.strip()
            if text and text not in cleaned:
                cleaned.append(text)
        return cleaned


class JoinDefinition(SemanticModel):
    """逻辑模型中的受控 join；只允许不放大事实表的方向。"""

    id: SemanticId
    from_table: str = Field(min_length=1, max_length=120)
    to_table: str = Field(min_length=1, max_length=120)
    from_column: str = Field(min_length=1, max_length=120)
    to_column: str = Field(min_length=1, max_length=120)
    join_type: Literal["inner", "left"] = "inner"
    cardinality: Literal["many_to_one", "one_to_one"] = "many_to_one"


class LogicalModel(SemanticModel):
    """单事实表 + 受控维表 join 的逻辑模型。"""

    id: SemanticId
    table: str = Field(min_length=1, max_length=120)
    time_dimension: SemanticId | None = None
    joins: list[JoinDefinition] = Field(default_factory=list, max_length=20)


class SemanticCatalog(SemanticModel):
    """一个数据源可匹配的语义目录；match_columns 用于稳定选目录。"""

    id: SemanticId
    name: str = Field(min_length=1, max_length=100)
    version: int = Field(default=1, ge=1)
    priority: int = Field(default=100, ge=0, le=1_000)
    match_columns: list[str] = Field(min_length=1, max_length=100)
    model: LogicalModel
    metrics: list[MetricDefinition] = Field(min_length=1, max_length=200)
    dimensions: list[DimensionDefinition] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def _validate_catalog(self) -> SemanticCatalog:
        metric_ids = [item.id for item in self.metrics]
        dimension_ids = [item.id for item in self.dimensions]
        if len(metric_ids) != len(set(metric_ids)):
            raise ValueError("duplicate metric id")
        if len(dimension_ids) != len(set(dimension_ids)):
            raise ValueError("duplicate dimension id")
        if self.model.time_dimension is not None and self.model.time_dimension not in dimension_ids:
            raise ValueError("time_dimension must reference a declared dimension")
        known_tables = {self.model.table, *(join.to_table for join in self.model.joins)}
        for metric in self.metrics:
            if metric.table is not None and metric.table not in known_tables:
                raise ValueError(f"metric {metric.id} references unknown table")
            unknown = set(metric.dimensions) - set(dimension_ids)
            if unknown:
                raise ValueError(f"metric {metric.id} references unknown dimensions: {unknown}")
        for dimension in self.dimensions:
            if dimension.table is not None and dimension.table not in known_tables:
                raise ValueError(f"dimension {dimension.id} references unknown table")
        return self


class MQLFilter(SemanticModel):
    """MQL 筛选条件；只允许值比较，不允许子查询或 SQL 片段。"""

    field: SemanticId
    op: Literal["=", "!=", "in", "not_in", ">", ">=", "<", "<=", "between"]
    value: str | int | float | bool | list[str | int | float | bool]

    @model_validator(mode="after")
    def _validate_value(self) -> MQLFilter:
        if self.op in {"in", "not_in"}:
            if not isinstance(self.value, list) or not self.value:
                raise ValueError("in/not_in requires a non-empty list")
        elif self.op == "between":
            if not isinstance(self.value, list) or len(self.value) != 2:
                raise ValueError("between requires exactly two values")
        elif isinstance(self.value, list):
            raise ValueError("scalar operator cannot accept a list")
        return self


class MQLTimeRange(SemanticModel):
    """时间范围；格式由时间维度的 format 决定。"""

    start: str | int | None = None
    end: str | int | None = None
    grain: Literal["day", "month", "quarter", "year"] = "month"

    @model_validator(mode="after")
    def _validate_range(self) -> MQLTimeRange:
        if self.start is None and self.end is None:
            raise ValueError("time_range requires start or end")
        return self


class MQLComparison(SemanticModel):
    """对比类型；mom=环比，yoy=同比。"""

    type: Literal["none", "mom", "yoy"] = "none"


class MQLOrder(SemanticModel):
    """排序字段必须是本查询的指标或维度。"""

    field: str = Field(min_length=1, max_length=120)
    direction: Literal["asc", "desc"] = "desc"


class MQLQuery(SemanticModel):
    """大模型唯一允许生成的查询契约；不包含 SQL。"""

    metrics: list[SemanticId] = Field(min_length=1, max_length=5)
    dimensions: list[SemanticId] = Field(default_factory=list, max_length=5)
    filters: list[MQLFilter] = Field(default_factory=list, max_length=10)
    time_range: MQLTimeRange | None = None
    comparison: MQLComparison = Field(default_factory=MQLComparison)
    order: list[MQLOrder] = Field(default_factory=list, max_length=5)
    limit: int = Field(default=100, ge=1, le=500)

    @model_validator(mode="after")
    def _validate_unique(self) -> MQLQuery:
        if len(self.metrics) != len(set(self.metrics)):
            raise ValueError("duplicate metric")
        if len(self.dimensions) != len(set(self.dimensions)):
            raise ValueError("duplicate dimension")
        if self.comparison.type != "none" and self.time_range is None:
            raise ValueError("comparison requires time_range")
        return self


class MetricExplanation(SemanticModel):
    """回答中展示给业务人员的指标口径。"""

    id: SemanticId
    name: str
    definition: str
    formula: str
    format: MetricFormat
    decimals: int = Field(default=2, ge=0, le=6)
    unit: str | None = None
    owner: str | None = None


class DimensionExplanation(SemanticModel):
    """回答中展示给业务人员的维度口径。"""

    id: SemanticId
    name: str
    type: DimensionType
    format: DimensionFormat


class SemanticExplanation(SemanticModel):
    """编译结果的业务解释，不包含数据库凭据或原始行。"""

    metrics: list[MetricExplanation]
    dimensions: list[DimensionExplanation]
    time_dimension: str | None = None
    time_range: MQLTimeRange | None = None
    comparison: Literal["none", "mom", "yoy"] = "none"


class CompiledSemanticQuery(SemanticModel):
    """确定性编译产物；SQL 只读且由服务端生成。"""

    catalog_id: SemanticId
    catalog_version: int
    dialect: str
    sql: str
    mql: MQLQuery
    explanation: SemanticExplanation


class SemanticParseResult(SemanticModel):
    """规则解析结果，供路由与调试接口共享。"""

    question: str
    matched: bool
    confidence: float = Field(ge=0, le=1)
    reason: str = ""
    query: MQLQuery | None = None
    matched_metric_ids: list[SemanticId] = Field(default_factory=list)
    matched_dimension_ids: list[SemanticId] = Field(default_factory=list)


class SemanticQuestionRequest(SemanticModel):
    """自然语言问题；只用于规则解析与路由预览，不直接执行。"""

    question: str = Field(min_length=1, max_length=10_000)


class SemanticCompileRequest(SemanticModel):
    """MQL 编译请求；不执行查询。"""

    mql: MQLQuery


class SemanticQueryRequest(SemanticModel):
    """MQL 查询请求；服务端负责编译、只读执行与审计。"""

    mql: MQLQuery
    max_rows: int | None = Field(default=None, ge=1, le=500)


class ContextItem(SemanticModel):
    """Context Pack 中的一条受控上下文。"""

    id: str = Field(min_length=1, max_length=160)
    kind: Literal["metric", "dimension", "join", "schema", "glossary", "evidence", "warning"]
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=4_000)
    authority: Literal["certified", "curated", "inferred"]
    score: float = Field(ge=0, le=1)
    token_estimate: int = Field(ge=0)
    source: str = Field(default="semantic_catalog", max_length=200)


class ContextBudget(SemanticModel):
    """Context Pack 的 token 预算与裁剪结果。"""

    max_tokens: int = Field(ge=128, le=100_000)
    used_tokens: int = Field(ge=0)
    dropped_items: int = Field(default=0, ge=0)
    trimmed: bool = False


class ContextCoverage(SemanticModel):
    """路由前的槽位覆盖检查。"""

    required_slots: list[str] = Field(default_factory=list)
    resolved_slots: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    ready: bool


class ContextPack(SemanticModel):
    """一次语义问数的受控上下文快照。"""

    question: str = Field(min_length=1, max_length=10_000)
    catalog_id: SemanticId
    catalog_version: int
    slots: dict[str, str] = Field(default_factory=dict)
    items: list[ContextItem] = Field(default_factory=list)
    budget: ContextBudget
    coverage: ContextCoverage
    trace: list[str] = Field(default_factory=list, max_length=100)
    warnings: list[str] = Field(default_factory=list, max_length=20)


class ContextPackRequest(SemanticModel):
    """构建 Context Pack 的请求。"""

    question: str = Field(min_length=1, max_length=10_000)
    max_tokens: int = Field(default=6_000, ge=128, le=100_000)


class SemanticCatalogRead(SemanticModel):
    """数据源当前匹配到的语义目录摘要。"""

    catalog_id: SemanticId
    name: str
    version: int
    model_table: str
    time_dimension: str | None = None
    metrics: list[MetricExplanation]
    dimensions: list[DimensionExplanation]


class SemanticQueryRead(SemanticModel):
    """MQL 查询结果；SQL 与审计号一起返回，便于证据核对。"""

    catalog_id: SemanticId
    catalog_version: int
    dialect: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int = Field(ge=0)
    audit_log_id: str
    artifact_id: str | None = None
    elapsed_ms: int = Field(ge=0)
    explanation: SemanticExplanation
