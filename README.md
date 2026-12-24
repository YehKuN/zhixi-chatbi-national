# 智析 ChatBI

> AI 对话式企业数据分析与可视化平台 · 第九届传智杯 AI WEB 网页开发挑战赛参赛作品 · Team YK

**在线演示：http://8.163.102.104:18080** — 已部署上线，评审期间保持可用。登录所需评审测试账号随提交包单独提供，不写入本仓库。

**代码仓库：https://github.com/YehKuN/zhixi-chatbi-national**

| 团队信息 | |
| --- | --- |
| 团队名称 / 编号 | Team YK / 43581（B 组） |
| 所属院校 | 广东东软学院 · 软件工程 |
| 参赛队员 | 叶锦豪、洪富凯 |
| 指导教师 | 黄淳笙 |

智析 ChatBI 让业务人员用一句中文问题完成“取数—分析—成图—解释”。平台把自然语言理解、受控分析 Agent、只读 SQL 网关、Python 沙箱和语义图谱组合成一条可审计、可回放、可验证的分析链路：模型负责理解与表达，运行时负责边界与证据，页面负责把结论、图表和依据放在同一个工作台里。

平台的两大核心能力是**智能问数**与**经营诊断**：前者回答“是多少、趋势如何”，后者回答“为什么变化、原因有多可信”。两者共用同一套指标语义、只读网关与证据链，但计算路径完全独立——问数走受控 Agent 工具调用，诊断走确定性算子流水线。


![智析 ChatBI 经营驾驶舱](assets/readme-dashboard.png)

## 项目解决什么问题

企业经营分析其实包含两类问题：一类是“是多少、趋势如何”，另一类是“为什么变化、原因是什么”。传统 BI 把前者做成了“业务提需求 → 分析师排期 → 写 SQL → 配图表 → 解释口径”的长链路，周期长、门槛高；后者更依赖分析师个人经验，归因过程难以复现，结论也难以复核。大模型聊天工具能给出看似合理的解释，但经常无法证明数字来自哪里，更无法证明“原因”是否成立，也不敢接入企业真实库。

智析 ChatBI 的答案是：**对话式交互 + 受控执行 + 证据链**，并把能力拆成两条互补路径——智能问数负责“把数取对、把图画对”，经营诊断负责“把原因找对、把可信度说清”。

- 对话即查询：中文问题直接进入分析流程，不需要写 SQL、拖字段、配图表。
- 受控执行：模型只能调用 4 个白名单工具，SQL 只读、结果限流、脚本隔离。
- 诊断可执行：把“为什么下降”编译成类型化配方 DAG，由 5 个确定性算子计算，不靠模型自由发挥。
- 诊断可验证：贡献和=总变化、份额和=1 等 7 项不变量先过关，再输出置信区间、稳健性与辛普森检查；不达标标记 invalid / insufficient。
- 证据可查：问数与诊断共用同一条证据链，每个结论回指 SQL 审计、查询结果、`evidence_id`、Artifact 与引用材料。
- 演示可复现：没有模型 Key 时仍可用内置数据完整演示；在线演示预置 6,180 笔「企业销售与回款经营数据（2026 演示）」、两套 UCI 公开数据集与 906 条电商合成订单。
- 真实可落地：支持 CSV / SQLite / MySQL / DuckDB / Excel / PostgreSQL，字段遮蔽确认后才能创建真实 Run。

## 两大核心能力

### 智能问数：一句话完成取数、成图与解释

智能问数把中文问题变成一次可审计的分析运行。模型负责理解问题、规划步骤和组织语言，真正的取数与计算由受控运行时完成；每个结论都能回指 SQL、结果集与产物。

```text
一句中文问题
   → 意图与计划（Session / Run，Pydantic 计划契约 + 归一化 + 定向修复）
   → 4 个白名单工具（run_sql_readonly / run_python / explore_datalink / commit_analysis_claims）
   → 证据链（SQL 审计号、结果集、Artifact、引用材料）
   → 流式回答 + 图表自动挂载 + CSV / 原图导出
```

| 环节 | 实现 |
| --- | --- |
| 模型边界 | 模型只做理解、规划与表达，不直接触库、不执行任意代码 |
| SQL 只读 | SQLGlot AST 校验、字段白名单、强制 LIMIT（默认 100 / 上限 500）、全量审计 |
| Python 沙箱 | Docker `--network none`、`--cpus 1`、`--memory 512m`、`--pids-limit 64`、`--cap-drop ALL`、只读根 |
| 失败处理 | 计划校验失败定向修复并限制重试；流式断线可续读；稳定错误码 |
| 证据追溯 | 结论回指 SQL、结果集、Artifact 与引用；工作台可回放 Trace DAG |
| 质量基线 | 20 题中文电商基准（0.05% 数值容差 + 单元格匹配）、178 条 Run 协议用例、Prompt A/B 实验 |

### 经营诊断：回答“为什么变化”

经营诊断面向“本月营收为什么下降”“各区域贡献如何”这类问题：系统把自然语言解析为结构化分析意图，再编译成可复现的分析配方，由确定性指标层与诊断算子完成计算，最终输出带证据、置信度和验证状态的结论与可视化。

```text
一句中文问题（如“本月营收为什么下降”）
   → 意图解析（指标 / 时间范围 / 对比基线 / 维度 / 筛选，歧义时最小化澄清）
   → 类型化配方 DAG（aggregate → compare → decompose → segment_scan → verify）
   → 5 个确定性算子 + 假设枚举
   → 7 项不变量 + 置信区间 + 稳健性 / 辛普森检查
   → 瀑布图 + 证据抽屉 + 结论 + CSV / 报告导出
```

| 能力 | 实现 |
| --- | --- |
| 指标语义 | 数据源 Schema 能力探测（measures / dimensions / time_columns）+ 中英文同义词映射；汇聚只接受可加总口径与四则运算，不接受任意 SQL；认证语义目录另由 `semantic_catalogs/*.yaml` 定义 |
| 类型化配方 | 意图编译为不可变 DAG，执行前做拓扑排序、环检测与类型检查；缓存键为 `recipe_hash + dataset_version` |
| 五个算子 | decompose（additive / mix / ratio）、segment_scan（BH 多重检验）、trend、correlate（辛普森检查）、rank |
| 证据与假设 | 每条结论绑定 `evidence_id`；支持 / 反证 / 未知并列；`score = effect × consistency × quality × (1 − 反证占比)` |
| 不变量验证 | 贡献和=总变化、份额和=1、分组合计=总值、日期覆盖、join 无膨胀、公式一致；失败标记 invalid / insufficient |
| 不确定性 | Wilson 区间、percentile bootstrap、双比例检验、Welch t；至少三窗方向稳健性；小样本不伪造区间 |
| 可复现与回放 | SSE 顺序 intent → recipe → step → evidence → verification → narrative → done；历史回放只读已保存结果，不重复调用模型或算子 |
| 评测结果 | 36 题题库：Recipe Validity 1.0000、EA 0.8611、Driver Recall@3 1.0000、Evidence Precision 0.8611、Unsupported Claim Rate 0.0000；自由 SQL / 语义 SQL 基线 EA 为 0.5278 / 0.5556 |
| 表述边界 | 使用“贡献、关联、可能”等表述，不宣称因果证明；辛普森方向反转时主动提示 |

## 核心功能

| 模块 | 能力 |
| --- | --- |
| 经营驾驶舱 | 指标卡（记录规模、回款达成率、覆盖月份、平均订单金额）、月度趋势、结构分布、分组排名与数据预警；预警可关注为监控项 |
| 智能工作台 | 独立全屏视图：历史会话切换、删除与分支、基于回答引用追问、来源表与证据链抽屉（查询/行数/产物/材料）、图表导出、入场动效、背景壁纸（图片 / MP4 循环，IndexedDB 持久化） |
| 智能问数 | 推荐问题、中文提问、阶段状态、DeepSeek 流式回答、自动挂载产物图表、失败降级与稳定错误码；支持认证指标语义快路径与 Context Pack |
| 洞察报告 | 结论、口径、证据状态与限制说明、报告内追问、报告工作台保存与只读分享、图表联动、Markdown / CSV 导出 |
| 经营诊断 | 意图解析、类型化配方、贡献分解、可能原因排序、不变量验证、一句话问诊断、CSV / 报告导出 |
| 情景模拟 | 当前期分组线性调整（-100%～+500%），返回情景总额、变动金额、分组明细与核对结果；分组可点选回填，明确不构成预测 |
| 异常雷达 | 指标 × 维度批量扫描（阈值与组合数可设），返回发现、严重度、主要变动来源与跳过原因；可一键带入诊断或加入关注 |
| 指标口径 | 展示当前数据源匹配的认证语义目录：指标定义、公式、格式、单位与可用维度，可带指标直接进入智能工作台问数 |
| 财务分析 | 自动识别收入、成本、费用、利润、回款、金额等财务字段，给出本期/上期、环比、结论核对、归因、主要拖累/拉动与可能原因；可带入情景模拟，无财务字段时提供模板下载与上传引导 |
| 数据资产 | CSV / SQLite / MySQL / DuckDB / Excel / PostgreSQL 接入、Schema 检查、字段遮蔽确认、DataLink 建图与版本、MCP 语义检索 |
| 订阅推送 | 推送通道（Webhook，仅管理员维护与测试）与订阅任务（自动周报 / 异常扫描，管理员与分析师可创建、启停、立即执行），结果 Markdown 与推送状态可查看 |
| 企业治理 | 三角色（企业管理员 / 分析师 / 查看者）、月度 Run / Token 配额、审计 CSV 导出、API Key 管理、行/列访问策略、指标授权、MCP 服务与定时调度 |
| 个人中心 / 帮助中心 | 我的关注、预警监控与检查历史、最近提醒、企业 Webhook；帮助中心按模块整理“可以做什么 / 可以这样问 / 容易踩的坑”并支持搜索 |
| 模型设置 | OpenAI-compatible 配置、能力探测、测试、激活；密钥只存服务端 |
| 平台管理台 | 独立管理员鉴权、企业与成员治理、停用与重置密码、Token 用量统计 |
| 开放接口 | `POST /v1/ask`、`GET /v1/runs/{id}`、产物查询；支持登录令牌或 `X-API-Key`，沿用企业作用域与角色权限 |
| 数据导出 | 看板 CSV、报告 CSV / Markdown、图表原图、诊断 CSV；统一 UTF-8 BOM 与 RFC 4180 转义 |

## 统一语义内核（国赛 P0-1）

国赛版在省赛代码基础上新增 `packages/semantic` 与 `semantic_catalogs/`，把“认证指标”从诊断引擎扩展到问数链路：

- **认证目录**：`semantic_catalogs/*.yaml` 定义指标、维度、时间字段与逻辑模型；指标公式只允许受限聚合、`CASE`、`NULLIF` 与四则运算，不接受任意 SQL。
- **MQL 契约**：模型只输出指标、维度、筛选、时间范围、对比与排序，不输出 SQL；未知字段或未认证指标直接拒绝。
- **确定性编译**：`MQL → SQLGlot AST → 方言 SQL`，同一指标同一问题生成同一条只读 SQL。
- **双路径回退**：命中认证指标走语义快路径；未命中或执行失败回退现有 Agent，不改变原有问数能力。
- **证据与口径**：查询复用 Data Gateway 的只读、LIMIT、遮蔽与审计；答案附 SQL 审计号、指标口径与返回行数。
- **Context Pack（P0-2）**：按认证指标卡、维度卡、join、Schema、术语与警告装配上下文，带 token 预算、覆盖检查与 trace；槽位不齐时回退 Agent，不静默猜。
- **评测门禁（P0-3）**：49 题 Golden Set 覆盖三套目录与诊断、报告、预测、未知指标/维度、多期对比、交叉维度等边界；`pytest` 中断言路由精确率/召回率、回退准确率、槽位准确率与编译成功率。
- **开关**：`SEMANTIC_ROUTER_MODE=shadow` 只记录候选、不改变答案；验收通过后改为 `on` 启用确定性快路径。

新增接口：

```text
GET  /datasources/{id}/semantic/catalog   当前数据源匹配的认证指标与维度
POST /datasources/{id}/semantic/context   中文问题 -> Context Pack（来源/预算/覆盖/trace）
POST /datasources/{id}/semantic/parse     中文问题 -> MQL（只解析，不执行）
POST /datasources/{id}/semantic/compile   MQL -> SQL 与口径（只编译，不执行）
POST /datasources/{id}/semantic/query     MQL -> 只读结果 + SQL 审计号
```

Shadow 观测与门禁报告见 [eval/README.md](eval/README.md)。当前 49 题回归：路由精确率 100%、召回率 100%、回退准确率 100%、槽位准确率 100%、编译成功率 100%；另有 8 条真实运行 shadow 观测（4 命中 / 4 回退 / 0 误路由）。这是规则回归集，真实流量仍需 `shadow` 观察。

### P1-1 分析闭环（已实施）

**分支会话**：`POST /sessions/{id}/branch` 从已完成的 Run 复制消息与证据，创建独立分支会话；源会话保持不变，新会话可继续追问。侧栏历史会话行新增分支按钮，默认从最近一次分析创建分支。迁移 `0035_session_branches` 记录 `parent_session_id` 与 `branched_from_run_id`。

**证据优先追问**：用户可以在任意一条助手回答下点“基于此回答追问”，系统把该回答的安全摘要作为 `context_evidence` 随下一次 Run 提交；Opening 把 `selected_evidence` 作为“追问指向”输入，但明确要求数值与产物必须由本 Run 重新查询和生成。迁移 `0036_run_context_evidence` 持久化证据上下文。

**报告工作台**：把一次已完成 Run 的回答固化为不可变报告快照，包含正文、证据材料与分享 token。迁移 `0037_reports` 新建 `reports` 表；洞察报告页新增“报告工作台”面板，可保存当前报告、查看已保存列表并复制只读分享链接；匿名分享页只展示标题、正文、证据与生成时间，不暴露任何内部 ID。

### P1 主动经营（已实施）

**主动异常**：`POST /datasources/{id}/anomaly/scan` 复用确定性诊断，按“默认指标 × 前两个维度 + 其他指标 × 默认维度”扫描显著变化，阈值默认 ±10%；高基数维度会跳过并在 `skipped` 中说明原因。`scripts/anomaly_scan.py` 支持 cron 或手工触发，`--fail-on-finding` 以退出码 3 告警。

**What-if**：`POST /datasources/{id}/what-if` 在当前期分组值上做线性调整（-100%～+500%），拒绝未知或重复分组，返回原总额、情景总额、差额与分组明细；结果明确标注“不构成预测或因果结论”。

新增接口：

```text
POST /sessions/{id}/branch                从已完成 Run 创建分支会话
POST /sessions/{id}/reports               把已完成 Run 的回答固化为报告
GET  /reports                             当前企业的报告列表
GET  /reports/{id}                        报告详情与分享 token
GET  /reports/shared/{token}              匿名只读分享页
POST /datasources/{id}/anomaly/scan       指标 × 维度主动异常扫描
POST /datasources/{id}/what-if            分组线性情景模拟
```

当前目录包含示例销售订单、UCI 银行营销、UCI 在线商店三套认证目录；默认 `shadow`，不改变生产行为。

### P1-2 企业治理（已实施）

**三角色**：`enterprise_admin` / `analyst` / `viewer`。迁移 `0038_enterprise_ecosystem` 把历史 `employee` 归一为 `analyst` 并重建角色约束；查看者只能浏览会话、数据源、报告与用量，写接口统一返回 `403 ROLE_FORBIDDEN`；平台管理员可在管理台直接调整成员角色，最后一名企业管理员不可被降级。

**月度配额**：`enterprises` 新增 `monthly_run_quota` / `monthly_token_quota`（留空即不限）。Run 创建前按企业自然月统计次数与 Token，超限返回 `429 QUOTA_EXCEEDED`，未配置配额的企业行为与之前完全一致。

**企业用量与审计导出**：`GET /enterprise/usage` 返回本月 Run / Token / 成员数与剩余配额；`GET /enterprise/audit/export` 输出 Run 级 CSV（含状态、完成度、模型、Token、SQL 查询次数），最多 10,000 行，UTF-8 BOM，不导出 SQL 原文与模型凭据。

**API Key**：管理员可为当前企业生成 `zx_` 前缀密钥，可限定 `read` / `write` 范围；服务端只保存 SHA-256 摘要与前 12 位前缀，明文仅创建时返回一次；撤销后立即失效，且 API Key 不能执行企业配置类写操作。

**企业治理页**：`/enterprise` 展示本月用量、配额进度、审计导出与 API Key 列表；平台管理台 `/admin` 支持成员角色下拉调整与企业配额设置。

### P2 生态出口（已实施）

开放接口用同一套企业作用域与角色判定，外部系统可直接嵌入问数与结果读取：

```text
POST /v1/ask                        提交问数（可复用 session_id 或指定 datasource_id）
GET  /v1/runs/{run_id}              查询 Run 状态与最终结果
GET  /v1/runs/{run_id}/artifacts    列出图表 / 表格 / CSV 等产物
GET  /enterprise/usage              企业本月用量与配额
GET  /enterprise/audit/export       Run 级审计 CSV
GET  /enterprise/api-keys           API Key 列表（仅管理员）
POST /enterprise/api-keys           生成 API Key（明文只返回一次）
DELETE /enterprise/api-keys/{id}    撤销 API Key
```

调用方式：`Authorization: Bearer <登录令牌>` 或 `X-API-Key: <zx_ 密钥>`。`POST /v1/ask` 返回 `202` 与 `run_id`，后续轮询 `GET /v1/runs/{run_id}` 直到 `succeeded` / `failed` / `canceled`，产物通过 `/v1/runs/{run_id}/artifacts` 获取。

### P1-2 企业治理（第二批：策略、授权与调度）

迁移 `0039_governance_ecosystem` 新增 5 张表（`data_access_policies` / `metric_grants` / `mcp_servers` / `scheduled_jobs` / `schedule_runs`），并给 `runs` 增加 `actor_role` 快照。

**行级策略**：按「企业 × 数据源 × 角色 × 表」配置过滤表达式（如 `region = '华东'`）。表达式只允许列比较、`IN`、`BETWEEN`、`LIKE` 与逻辑组合，禁止子查询、聚合和任意函数；网关在执行前用 SQLGlot 把条件注入顶层 `FROM`/`JOIN` 并重新过只读门禁，预览同样受限。无法安全注入的查询直接拒绝（`POLICY_INVALID`）。

**列级遮蔽策略化**：策略里的 `mask_columns` 与数据源自身 `mask_fields` 合并后按角色生效，命中列统一输出 `***`；管理员不受 analyst/viewer 策略影响。

**指标级权限**：`metric_grants` 为角色维护指标白名单；语义目录、Context Pack 只展示允许指标，编译/查询未授权指标返回 `403 METRIC_FORBIDDEN`。没有授权记录时保持“全部指标可用”。

**通用 MCP 客户端**：`mcp_servers` 登记外部 MCP 服务，只允许调用 `allowed_tools` 白名单；凭据只保存环境变量名（`auth_env_key`），调用时临时读取，不落库、不进日志与响应；超时上限 60 秒。

**定时告警与自动周报**：任务表达式支持 `every:<分钟>`、`daily:<HH:MM>`、`weekly:<1-7>:<HH:MM>`（Asia/Shanghai 计算，UTC 存储）。调度器随 API 进程启动，到期执行异常扫描或生成周报（分析次数、Token、异常明细），运行记录与 Markdown 可在企业治理页查看；`SCHEDULER_ENABLED=false` 可关闭。

**新数据源类型**：DuckDB 文件（`.duckdb` 只读打开）、Excel（`.xlsx` 首个工作表）与 PostgreSQL（`public` Schema、只读事务 + `statement_timeout`）。CSV 继续使用 DuckDB 方言，PostgreSQL 使用 `postgres` 方言，SQL Guard 与审计链路保持一致。

新增接口：

```text
GET|POST        /enterprise/access-policies        查看 / 保存访问策略
PATCH|DELETE    /enterprise/access-policies/{id}   更新 / 删除访问策略
GET             /enterprise/metric-grants          指标白名单
PUT             /enterprise/metric-grants          替换某角色指标白名单
GET|POST        /enterprise/mcp-servers            登记 MCP 服务
PATCH|DELETE    /enterprise/mcp-servers/{id}       更新 / 删除 MCP 服务
GET             /enterprise/mcp-servers/{id}/tools 白名单工具列表
POST            /enterprise/mcp-servers/{id}/tools/{tool}  受控调用 MCP 工具
GET|POST        /enterprise/schedules              定时任务
PATCH|DELETE    /enterprise/schedules/{id}         更新 / 删除定时任务
POST            /enterprise/schedules/{id}/run     立即执行一次
GET             /enterprise/schedules/{id}/runs    运行历史（含周报 Markdown）
```

### 个人中心与帮助中心（已实施）

迁移 `0040_favorites_monitor` 新增 4 张表（`user_favorites` / `monitors` / `monitor_runs` / `webhook_endpoints`）。

**关注与个人中心**：驾驶舱预警行新增关注与监控入口，报告与会话同样可收藏；`/me` 汇总我的关注、监控项与待处理变化，按企业 + 用户双重隔离。个人中心与帮助中心配色对齐系统双主题（夜间深蓝玻璃 + 青色点缀，日间浅蓝紫白卡）。

**预警监控**：把一条预警变成定期检查，调度支持 `every:<分钟>`、`daily:<HH:MM>`、`weekly:<1-7>:<HH:MM>`；`MonitorDispatcher` 随 API 进程按调度重跑同一预警口径，记录 `ok / changed / resolved / failed` 状态与检查历史，支持立即检查、暂停与恢复。

**企业 Webhook**：仅企业管理员可配置，回调 URL 加密存储、接口只回脱敏地址，测试推送与正式推送均做 SSRF 防护（仅开发环境允许内网地址）；监控状态变化时写入站内提醒并推送 Webhook。

**帮助中心**：`/help` 按模块整理“可以做什么 / 可以这样问 / 容易踩的坑”，支持关键词搜索与直达对应模块。

新增接口：

```text
GET         /me/summary                  个人中心汇总
GET|POST    /me/favorites                我的关注列表 / 新增关注
DELETE      /me/favorites/{id}           取消关注
GET|POST    /me/monitors                 监控列表 / 创建监控
PATCH|DELETE /me/monitors/{id}           暂停恢复 / 删除监控
POST        /me/monitors/{id}/check      立即检查一次
GET         /me/monitors/{id}/runs       检查历史
GET|POST    /enterprise/webhooks         企业 Webhook 列表 / 新增（仅管理员）
PATCH|DELETE /enterprise/webhooks/{id}   更新 / 删除 Webhook
POST        /enterprise/webhooks/{id}/test 测试推送
```

### 业务扩展模块（V2.7）

侧边栏从 8 项扩展为 12 项：新增「情景模拟」「异常雷达」「指标口径」「订阅推送」，把「收支管理」重构为「财务分析」、「数据资产台账」并入「数据资产」；底部新增「个人中心 / 帮助中心」入口；「企业治理」仅企业管理员可见。人群与视觉沿用驾驶舱深蓝玻璃与日间浅蓝紫双主题。

**情景模拟**：复用经营诊断的当前期分组值做确定性线性调整（分组幅度 -100%～+500%），返回当前期总额、情景总额、变动金额与幅度及分表明细；分组名不在当前期数据时返回可选分组，可点选回填。

**异常雷达**：按「默认指标 × 前两个维度 + 其他指标 × 默认维度」批量执行确定性诊断，返回异常发现、严重度、主要变动来源与未扫描组合的原因；每条发现可一键「用诊断解释」带入经营诊断并执行，也可加入关注。

**指标口径**：展示当前数据源匹配到的认证语义目录（指标定义、公式、格式、单位、负责人与可用维度），每个指标可带着指标名直接进入智能工作台问数（`/ask?workspace=...&q=...`）。

**财务分析**：识别名称含收入、成本、费用、利润、金额、回款、余额等财务类字段，给出本期/上期、环比变化、结论核对、归因叙述、主要拖累/拉动分组、可能原因与「带入情景模拟」；数据源无财务字段时提供财务数据模板 CSV 下载与接入引导。

**订阅推送**：把自动周报与异常扫描配置成订阅任务，到期执行后把结果推送到钉钉/飞书/企微等机器人 Webhook（`config.push_webhook=true` 开启推送）；脱敏通道列表对所有角色可见，通道维护与测试推送仅管理员，订阅创建/启停/立即执行对管理员与分析师开放；运行结果 Markdown 可在页面查看。

新增/调整接口：

```text
POST /datasources/{id}/what-if            情景模拟（已有能力，接入前端）
POST /datasources/{id}/anomaly/scan       异常雷达扫描（已有能力，接入前端）
GET  /datasources/{id}/semantic/catalog   指标口径目录（已有能力，接入前端）
GET|POST /enterprise/schedules            订阅任务（写操作对管理员与分析师开放）
PATCH /enterprise/schedules/{id}          更新计划 / 启停 / 推送开关
GET  /enterprise/schedules/{id}/runs      运行历史
GET  /enterprise/webhooks                 推送通道脱敏列表（所有已登录角色）
```

`ScheduleService.execute_job` 在任务完成后按订阅配置向企业启用的 Webhook 推送 `schedule.succeeded / schedule.failed` 事件（含摘要与 Markdown），推送失败不影响任务执行结果。

### 演示数据集：企业销售与回款经营数据（2026）

- 文件：`data/demo/enterprise_sales_2026.csv`；生成器：`tools/generate_enterprise_dataset.py`（固定种子 `20261221`，可重复生成完全一致的结果）。
- 规模：**6,180 笔订单、560 家客户、2026-01 ~ 2026-11 共 11 个月、20 个字段**，约 1.3 MB。
- 字段：`order_id, order_date, month, month_num, region, city, customer_id, customer_name, customer_segment, industry, product, channel, payment_status, paid_flag, order_amount, cost_amount, expense_amount, gross_profit, net_profit, sales_rep`。
- 分布特征（按真实 B2B 业务形态配额生成）：
  - 区域：华东 30% / 华南 19% / 华北 17% / 西南 12% / 华中 12% / 东北 10%，按城市分层；
  - 渠道：直销 38% / 渠道代理 27% / 线上推广 20% / 行业合作 15%；
  - 产品线：基础版订阅、智能分析平台、销售预测模块、数据治理服务、行业解决方案（客单与成本率各不相同）；
  - 客户分层：战略客户 / 重点客户 / 成长客户 / 标准客户；回款状态：已回款 / 部分回款 / 未回款（整体回款达成率 78.9%，东北最低 66.4%）；
  - 季节性与趋势：2 月春节最低（380 单），6 月与 11 月冲刺（650 / 640 单），月度营收 1,918 万 ~ 3,264 万；
  - 真实噪声：44 个缺失单元格、12 笔战略折让导致的负净利订单、约 6% 大单长尾。
- 内置业务信号（用于展示与测试）：
  - 2026 年 11 月 vs 10 月订单金额 **+17.51%**（3,264 万 vs 2,778 万）：华东 +253.6 万（贡献 52.1%）、华南 +152.9 万、东北 **-92.7 万**（拖累）；净利润 +12.90%、毛利 +16.07%、成本 +19.84%、费用 **+31.12%**（高严重度）；
  - 行业合作渠道 +69%、销售预测模块 +39%，基础版订阅接近持平；
  - 驾驶舱预警：「东北」回款达成率偏低（66.4% vs 整体 78.9%）、月度回款达成率最高为 2 月、存在 44 个缺失单元格。
- 覆盖能力：命中 `chatbi_sales` 认证语义目录（销售额 / 毛利 / 订单量 / 客户数 / 客单价 / 毛利率，9 个维度），可完整演示经营驾驶舱、经营诊断、异常雷达、情景模拟、指标口径、财务分析（订单金额 / 成本 / 费用 / 毛利 / 净利润 / 回款订单数）、订阅推送与个人中心预警关注；`customer_name` 有 560 个取值，用于演示维度基数上限提示（超过 60 个）。
- 配套后端调整：`dataset_overview.py` 新增 `paid_flag` 目标列（回款达成率）与 `order_amount` 均值口径（¥）；`diagnosis_service.py` 补齐上述字段的中文标签，并修复 `DECIMAL(p,s)` 等参数化数值/时间类型识别（此前 DuckDB 推断的 `DECIMAL(8,2)` 会被误当成分组维度）；新增 `test_diagnosis_capabilities_treats_decimal_columns_as_measures`。
- 导入方式：本地与生产均通过 `POST /datasources/upload` 上传 CSV 并确认遮蔽字段完成，数据源名称为「企业销售与回款经营数据（2026 演示）」，因列表按 `updated_at` 倒序而成为默认工作空间；生产数据源 id `datasource_20261221132227541425_78238ad2f974`（V2.7.1 已同步生产并完成登录态线上验收）。

## 界面预览

| 经营驾驶舱 | 智能问数 |
| --- | --- |
| ![经营驾驶舱](assets/readme-dashboard.png) | ![智能问数](assets/readme-query.png) |

| 智能工作台 | 洞察报告 |
| --- | --- |
| ![智能工作台](assets/readme-workbench.png) | ![洞察报告](assets/readme-report.png) |

| 经营诊断 | 情景模拟 |
| --- | --- |
| ![经营诊断](assets/readme-diagnosis.png) | ![情景模拟](assets/readme-scenario.png) |

| 异常雷达 | 指标口径 |
| --- | --- |
| ![异常雷达](assets/readme-radar.png) | ![指标口径](assets/readme-metrics.png) |

| 财务分析 | 数据资产 |
| --- | --- |
| ![财务分析](assets/readme-finance.png) | ![数据资产](assets/readme-datasource.png) |

| 订阅推送 | 企业治理 |
| --- | --- |
| ![订阅推送](assets/readme-subscribe.png) | ![企业治理](assets/readme-governance.png) |

| 个人中心 | 帮助中心 |
| --- | --- |
| ![个人中心](assets/readme-personal.png) | ![帮助中心](assets/readme-help.png) |

| 模型设置 | 平台管理台 |
| --- | --- |
| ![模型设置](assets/readme-model.png) | ![平台管理台](assets/readme-admin.png) |

## 真实企业数据

平台已接入两套公开、可追溯的真实企业数据，放在 `data/public/`，字段说明、来源与 DOI 见 [data/public/README.md](data/public/README.md)。

| 数据集 | 规模 | 来源 |
| --- | --- | --- |
| UCI Bank Marketing（银行电话营销） | 45,211 条 | UCI ID 222，DOI 10.24432/C5K306 |
| UCI Online Shoppers（在线商店访客） | 12,330 条会话 | UCI ID 468，DOI 10.24432/C5F88Q |

两套数据均在「数据资产」中完成 Schema 检查与遮蔽字段确认，并已构建 DataLink 语义图谱，可直接用于智能问数和证据链分析。

在线演示同时预置合成演示数据集「企业销售与回款经营数据（2026 演示）」（6,180 笔订单，字段与内置信号见上文），名称中已标注“演示”，与两套公开真实数据并存；不涉及任何企业真实业务数据。

## 技术架构

```text
Browser (Vue 3 + TS + Pinia + ECharts)
   │  HTTP / SSE
   ▼
FastAPI 主服务 (8280, 单 worker)
   ├── Session / Run / Event / Artifact API
   ├── DeepSeek Responses 流式代理（密钥仅服务端）
   └── 受控分析运行时
         ├── Agent Runtime（LangGraph 状态机 + 4 个白名单工具）
         ├── SQL 只读网关（SQLGlot AST + 字段白名单 + LIMIT + 审计）
         ├── Python Docker Sandbox（无网络 / 只读 / 资源限额）
         └── DataLink 客户端（REST + MCP）
   │
   ├── Metadata SQLite（Session / Run / Event / Audit / Artifact）
   └── storage/（datasources / artifacts / traces / workspaces）

DataLink 语义服务 (8281)  ← Schema 建图 / 语义检索 / 版本管理 / MCP
DeepSeek Responses API    ← deepseek-flash（stream=true）
```

**目录结构**

```text
apps/web                 Vue 3 前端（11 个视图组件、12 条路由、47 个测试文件）
apps/api                 FastAPI 主服务（application / runtime / server）
packages/agent_runtime   受控分析 Agent（状态机、合同、校验、上下文预算）
packages/semantic        认证指标语义内核（MQL 契约、确定性编译、Context Pack 与路由）
packages/data_gateway    SQL 只读网关与连接器
packages/contracts       跨层数据契约与 Run 事件
packages/metadata        SQLAlchemy 模型与仓储（32 张表、40 个迁移）
services/datalink        语义图谱服务（REST + MCP）
semantic_catalogs        三套认证语义目录（示例销售订单 / UCI 银行营销 / UCI 在线商店）
data/demo                企业销售与回款演示数据（6,180 条）与 906 条电商演示订单
data/public              两套 UCI 真实企业数据（银行营销 / 在线商店）
data/benchmark           20 题中文电商评测集（gold SQL + 期望答案）
tests                    后端测试（68 个测试文件、900 项用例）
deploy                   生产镜像、Compose、Nginx 与沙箱 Dockerfile
```

## 快速开始

### 环境要求

- Windows 10/11
- Python 3.12（`py -3.12`）
- Node.js 22.12 或更新版本
- Docker（推荐；未安装时自动降级到本地 `.venv-sandbox`，隔离能力较弱）
- 可选：DeepSeek API Key（不配置时自动进入演示模式）

### 一键启动

首次运行：

```bat
安装并启动智析ChatBI.bat
```

后续启动 / 停止 / 状态：

```bat
启动智析ChatBI.bat
停止智析ChatBI.bat
查看智析ChatBI状态.bat
```

启动完成后：

| 服务 | 地址 |
| --- | --- |
| Web | http://127.0.0.1:5280/workspace |
| API | http://127.0.0.1:8280/health |
| DataLink | http://127.0.0.1:8281/health |

### 手动启动

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install uv
.venv\Scripts\uv.exe sync --locked --group dev
powershell -ExecutionPolicy Bypass -File scripts\install-frontend.ps1
.venv\Scripts\python.exe -m tools.prepare_local
.venv\Scripts\python.exe -m alembic upgrade head
powershell -ExecutionPolicy Bypass -File scripts\dev-services.ps1 -Action Start
```

### 无 Docker 环境（本地沙箱降级）

未安装 Docker 时，平台自动使用 `.venv-sandbox` 执行 Python 分析与图表生成。首次准备：

```powershell
py -3.12 -m venv .venv-sandbox
.venv-sandbox\Scripts\python.exe -m pip install pandas==2.2.3 numpy==2.2.0 matplotlib==3.9.3 seaborn==0.13.2 openpyxl==3.1.5
```

`SANDBOX_MODE=auto` 在没有 Docker CLI 时自动选择本地沙箱；`docker` 强制容器；`local` 强制本地。本地沙箱固定入口脚本、工作目录、超时并禁用网络访问，但不提供容器级文件系统隔离，只适合可信数据的本机演示。

### 环境变量

复制 `.env.example` 为 `.env`，按需填写。**不要把 `.env` 提交到仓库。**

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `SECRET_MASTER_KEY` | 生产必填 | 服务端加密模型凭据；本地可留空 |
| `DEEPSEEK_API_KEY` | 可选 | 启用真实 DeepSeek 问数；缺失时进入演示模式 |
| `DEEPSEEK_BASE_URL` | 否 | 默认 `https://api.deepseek.com` |
| `DEEPSEEK_MODEL` | 否 | 默认 `deepseek-flash` |
| `SANDBOX_MODE` | 否 | `auto` / `docker` / `local`；默认 `auto` |
| `SANDBOX_PYTHON` | 否 | 本地沙箱解释器路径；默认 `.venv-sandbox` |
| `CORS_ORIGINS` | 是 | 前端来源白名单，默认 `http://localhost:5280` |
| `METADATA_DATABASE_URL` | 是 | 默认 `sqlite+aiosqlite:///./storage/metadata.db` |
| `DATALINK_BASE_URL` / `DATALINK_MCP_URL` | 是 | 默认 `http://localhost:8281` 与 `/mcp` |
| `DATALINK_LLM_*` | 建图时 | DataLink 建图模型配置，密钥只走环境变量 |
| `SEMANTIC_CATALOG_ROOT` | 否 | 认证语义目录根目录，默认 `./semantic_catalogs` |
| `SEMANTIC_ROUTER_MODE` | 否 | `off` / `shadow` / `on`；默认 `shadow`，只记录候选不改变答案 |
| `SEMANTIC_ROUTER_MIN_CONFIDENCE` | 否 | 语义快路径最低置信度，默认 `0.7` |

完整的 100+ 项配置见 [.env.example](.env.example)，逐项含义与生产部署步骤见提交包中的《配置与体验说明》。

## 测试与质量

```powershell
# 后端（默认排除 live_model / live_docker）
.venv\Scripts\python.exe -m pytest

# 前端
npm run test
npm run typecheck
npm run build

# SQL 规范
.venv\Scripts\ruff.exe check apps\api packages tests tools
```

当前本地基线（2026-12-21，V2.8-National 封装前实测）：后端 Pytest **900 项通过**（含 28 项统一语义内核测试、2 项分支会话测试、12 项 P1 闭环测试、7 项企业治理测试、8 项策略/授权/MCP/调度与新数据源测试、12 项关注监控与 Webhook 测试、2 项订阅推送测试、1 项 DECIMAL 小数类型诊断回归测试），前端 Vitest **47 个文件 / 311 项通过**，Ruff、vue-tsc 与 Vite 生产构建通过。AI 质量另有 20 题中文电商基准（0.05% 数值容差 + 单元格匹配）、49 题语义路由 Golden Set、178 条 Run 协议路由用例与 Prompt A/B 实验脚本，详见提交包中的《AI 能力说明》。

> 说明：仓库中的 `live_model` / `live_docker` 用例默认不进入门禁，需要真实 Key 或本地 Sandbox 镜像时单独执行。

## 文档

| 文档 | 内容 |
| --- | --- |
| 《作品说明文档》 | 项目总文档（52 页，含目录、31 幅硕士论文风格图（用例图 / 活动图 / 功能结构图 / 架构图 / 类图 / E-R 图 / 部署拓扑图 / 流程图 / 时序图 / 信息图，含 13 张国赛版页面截图）与 30 张表）：项目说明、需求分析、系统架构、AI 技术方案、核心功能实现（含 3 段核心代码）、测试与部署、创新点与价值、总结与展望；附录含提交材料清单、配置与测试摘要、已知限制、接口、完整诊断案例、评审演示脚本、评分维度对照、代码与文档索引、核心公式与测试用例索引 |
| 《技术文档》 | 30 页技术版（满足 ≤30 页要求，24 幅图与 19 张表）：项目概述、需求分析（活动图 / 用例图 / 用例说明 / 追踪矩阵）、系统架构（架构图 / 功能结构图 / 类图 / E-R 图与表结构 / 部署拓扑 / SQL 网关流程）、AI 技术方案（时序图 / 语义内核 / RAG / 诊断流程与交互时序 / Prompt 预算 / 评测信息图）、核心功能（产品截图 / 数据集画像 / 2 段核心代码）、测试与部署（功能与非功能测试表）、创新与方案对比 |
| 《AI 能力说明》 | AI 定位与边界、模型选型与可替换性、Agent 编排与工具契约、Prompt 与 Context Pack、统一语义内核、诊断引擎中的 AI 角色与评测、安全可控机制、边界场景与局限（5 页） |
| 《测试说明》 | 测试环境、构建与静态检查、900 项后端测试、311 项前端测试、AI 质量评测、端到端与线上验收、安全与权限验证、性能与兼容性、缺陷修复复验（4 页） |
| 《配置与体验说明》 | 环境要求、目录与依赖、环境变量、本地启动、生产部署/备份/回滚、评审体验路径、常见问题与验收清单（4 页） |
| `README.md` / `.env.example` | 本文件与完整环境变量模板（100+ 项） |

## 安全边界

- API Key 只从服务端环境变量读取，不进入前端 bundle、浏览器存储、日志或文档。
- SQL 经过 SQLGlot AST 只读校验，拒绝写语句；默认 `LIMIT 100`，最大 `LIMIT 500`。
- Python 分析在 Docker 中执行：`--network none`、`--cpus 1`、`--memory 512m`、`--pids-limit 64`、`--cap-drop ALL`、只读根文件系统。
- 字段遮蔽需显式确认，未确认的数据源不能创建真实 Run。
- 企业角色与开放接口：查看者只读；企业配置类写操作仅企业管理员可执行；API Key 只存 SHA-256 摘要，可按 `read` / `write` 收敛权限并随时撤销，且不能替代登录态执行企业配置变更。
- 行级策略在网关层用 AST 注入并二次校验，表达式不允许子查询或函数；MCP 凭据只保存环境变量名，工具调用受白名单约束。
- 在线演示预置两套公开真实数据集（UCI Bank Marketing / Online Shoppers，界面标注“真实数据”）与合成演示数据集「企业销售与回款经营数据（2026 演示）」（名称中标注“演示”）；不涉及任何企业真实业务数据。

## 团队

| 项目 | 内容 |
| --- | --- |
| 团队名称 | Team YK |
| 所属院校 | 广东东软学院 |
| 团队成员 | 叶锦豪、洪富凯 |
| 指导教师 | 黄淳笙 |
| 作品编号 | #816 |

## 版本

V2.8-National · 2026-12-21 · 国赛正式版（封装）：在 V2.7.1 基础上完成国赛能力收口——统一语义内核（P0-1/2/3）、分析闭环、主动经营、企业治理与生态出口、个人中心/帮助中心、V2.7 业务扩展模块与「企业销售与回款经营数据（2026 演示）」演示数据集全部纳入；README 界面预览更新为覆盖全部 12 个侧栏模块与个人中心、帮助中心、模型设置、平台管理台的全套 16 张国赛版截图；同步更新五份提交文档与国赛作品提交包，本地、GitHub 仓库（标签 `v2.8.0-national`）与生产环境三端对齐；生产环境已完成登录态线上验收。

V2.7.1-National · 2026-12-21 · 国赛开发版（补充「企业销售与回款经营数据（2026）」演示数据集、诊断/概览字段标签与 DECIMAL 类型修复；已同步生产并完成登录态线上验收）

V2.7-National · 2026-12-21 · 国赛开发版（在 V2.6 基础上新增业务扩展模块：情景模拟、异常雷达、指标口径、财务分析、订阅推送；侧边栏重构并纳入个人中心/帮助中心，企业治理按角色显示；V2.7 已同步生产并完成线上验收）

V2.6-National · 2026-12-16 · 国赛开发版（在 V2.5 基础上新增个人中心与帮助中心：预警/报告/会话关注、预警定期监控与检查历史、企业 Webhook 通知、`/me` 与 `/help` 页面，个人中心与帮助中心配色对齐系统双主题；V2.6 已同步生产并完成线上验收）

V2.5-National · 2026-12-12 · 国赛开发版（在 V2.4 基础上新增 P1-2 企业治理与 P2 生态出口：三角色、月度配额、审计导出、API Key、`/v1` 开放接口、行/列策略、指标授权、MCP 客户端、定时告警与周报、DuckDB/Excel/PostgreSQL 数据源；V2.5 已同步生产并完成线上验收。2026-12-12 热修复：入口 HTML 改为 `no-store`，路由对 chunk 加载失败做一次性自愈刷新，缺失 JS 由 nginx 返回自愈脚本而非 404）

