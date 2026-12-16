# 智析 ChatBI 国赛版 · 关注中心与预警监控设计

- 日期：2026-12-15
- 基线提交：`d9f1adb`
- 状态：叶哥已确认（存储方案、交互决定、数据模型与接口、界面与验收）

## 1. 问题

三个看起来能用、实际是空壳的入口：

1. 顶栏「帮助中心」只弹一句「即将开放」（`ChatBIDashboard.vue` 顶栏按钮）。
2. 驾驶舱「数据预警」整行是一个 `<button>`，末尾「关注」只是 `<em>` 文本，点哪都只弹提示；后端没有任何关注或订阅的表与接口。
3. 侧栏底部只有身份弹层，没有个人中心，关注了也无处可看。

背后缺的是同一样东西：**用户表达「这件事我要持续看」之后，系统没有承接它的地方**。

## 2. 目标与非目标

**目标**：把「关注」做成有落点、可回访、可自动检查的动作，并让帮助中心从死链变成解决具体卡点的入口。

**非目标**：

- 不做邮件通知（SMTP 在演示环境无法真实验证）。
- 不做任意自然语言问题的定时重跑，只监控已有预警项。
- 不改「预警由 overview 聚合产生」这件事本身，只给它加结构化字段。
- 不引入新的前端 UI 框架或状态库。

## 3. 后端设计

### 3.1 预警结构化

`dataset_overview.py` 目前把数值拼进预警标题与描述（如「月度转化率最高为 6 月（10.9%）」），标题随数据变化而不稳定，无法作为监控键。给 `DatasetAlertRead` 增加三个可选字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | `str \| None` | 预警类型：`group_low`（分组偏低）、`month_peak`（月度峰值）、`missing_cells`（缺失单元格） |
| `subject` | `str \| None` | 主体：分组名或月份；无主体的预警为 `None` |
| `value` | `float \| None` | 该预警对应的数值（百分比或条数），用于阈值比较 |

三个字段都可为空，旧调用方不受影响。生成预警时同步填充。监控指纹为 `code + subject`。

已知边界：`_alerts()` 目前只返回前 3 条（`alerts[:3]`），因此可被监控的是当前页面上可见的那 3 条，本轮不扩大。

### 3.2 数据表（迁移 `0040_favorites_monitor`）

| 表 | 字段 | 约束 |
|---|---|---|
| `user_favorites` | `id`、`enterprise_id`、`user_id`、`target_type`(`alert/report/session`)、`target_key`、`title`、`subtitle`、`meta_json`、`created_at`、`updated_at` | 唯一 `(user_id, target_type, target_key)`；索引 `(enterprise_id, user_id)` |
| `monitors` | `id`、`enterprise_id`、`user_id`、`datasource_id`、`alert_code`、`alert_subject`、`title`、`threshold_pct`、`schedule_spec`、`state`(`active/paused`)、`last_status`(`ok/changed/resolved/failed`)、`last_value`、`last_detail`、`last_checked_at`、`created_at`、`updated_at` | 唯一 `(user_id, datasource_id, alert_code, alert_subject)`；索引 `(state, last_checked_at)` |
| `monitor_runs` | `id`、`monitor_id`、`status`、`summary`、`value`、`created_at` | 索引 `(monitor_id, created_at)` |
| `webhook_endpoints` | `id`、`enterprise_id`、`name`、`url_ciphertext`、`enabled`、`last_status`、`last_error`、`last_sent_at`、`created_at`、`updated_at` | 索引 `(enterprise_id)` |

`alert_subject` 允许为 `NULL`（无主体预警），唯一约束在 SQLite 中需用表达式或写入空字符串规避；实现统一写空字符串，读取时转 `None`。

### 3.3 接口

个人数据（任何已登录角色可用，`viewer` 也可关注与建监控）：

- `GET /me/summary`：关注数（按类型）、监控数（active / changed）、最近一次提醒时间。
- `GET /me/favorites?target_type=`、`POST /me/favorites`、`DELETE /me/favorites/{id}`；`POST` 按唯一键幂等 upsert。
- `GET /me/monitors`、`POST /me/monitors`、`PATCH /me/monitors/{id}`（`state` / `threshold_pct` / `schedule_spec`）、`DELETE /me/monitors/{id}`。
- `POST /me/monitors/{id}/check`：立即执行一次，返回本次 `MonitorRunRead`。
- `GET /me/monitors/{id}/runs?limit=20`。

企业配置（仅 `enterprise_admin`，沿用 `require_admin_write`）：

- `GET /enterprise/webhooks`：只返回 `id`、`name`、`url_masked`（如 `https://oapi.dingtalk.com/robot/send?access_token=****`）、`enabled`、`last_status`、`last_error`、`last_sent_at`。
- `POST /enterprise/webhooks`、`PATCH /enterprise/webhooks/{id}`、`DELETE /enterprise/webhooks/{id}`。
- `POST /enterprise/webhooks/{id}/test`：发一条固定样例，返回 `status_code` 与耗时。

所有 `/me/*` 一律按 `enterprise_id + user_id` 双重过滤，跨企业返回 404。

### 3.4 监控检查流程

复用 `DatasetOverviewService.get(datasource_id, refresh=True)`（绕过 `OverviewCache`）：

1. 取回 overview，在 `alerts` 中按 `code + subject` 匹配。
2. 匹配不到 → `resolved`，`summary` 写「预警已解除」。
3. 匹配到且 `value` 与 `last_value` 的绝对差 `>= threshold_pct` → `changed`，`summary` 写变化前后数值。
4. 匹配到且差值未达阈值 → `ok`。
5. 任一步异常 → `failed`，`summary` 记录错误信息，`last_status` 同步为 `failed`。

每次检查写一条 `monitor_runs` 并更新 `monitors.last_*`。`changed` 与 `resolved` 触发提醒。

### 3.5 调度与外发

- 扩展现有 `ScheduleDispatcher`：每个 tick 扫描 `state = 'active'` 且按 `schedule_spec` 到期的监控项，逐个执行 3.4。
- `schedule_spec` 复用现有 `validate_schedule_spec`（`every:<分钟>` / `daily:<HH:MM>` / `weekly:<1-7>:<HH:MM>`），默认 `daily:09:00`。
- 站内提醒：不做服务端已读状态。`GET /me/summary` 返回 `last_change_at`（最近一次 `changed`/`resolved` 的时间），前端在本地记录 `chatbi.me.lastSeenAt`，晚于该时间的记录计为未读，顶栏红点读这个差值；进入 `/me` 时刷新 `lastSeenAt`。
- Webhook 推送：`POST` JSON `{event: "monitor.changed" | "monitor.resolved", monitor: {id, title}, datasource: {id, name}, previous, current, checked_at}`，5 秒超时。
- 外发安全：仅允许 `http/https`；`APP_ENV != development` 时拒绝回环与内网地址（`127.0.0.0/8`、`10.0.0.0/8`、`172.16.0.0/12`、`192.168.0.0/16`、`169.254.0.0/16`、`::1`）；失败只记录 `last_error`，不重试。

## 4. 前端设计

### 4.1 个人中心 `/me`

四个区块（左侧锚点导航，右侧内容）：

| 区块 | 内容 |
|---|---|
| 我的监控 | 预警标题、数据源、阈值、调度、上次检查时间、状态徽章（正常/已变化/已解除/失败）；操作：立即检查、暂停/恢复、查看历史、删除 |
| 我的关注 | 分「预警 / 报告 / 会话」三组；点击回到原处；可取消关注 |
| 提醒记录 | 按时间倒序展示 `monitor_runs` 中 `changed` / `resolved` 的记录，含变化前后 |
| 账号 | 身份、企业、企业 ID、角色、退出登录 |

入口：侧栏底部身份卡改为链接到 `/me`；原弹层保留「模型与引擎设置」「退出登录」。不新增一级导航项。

### 4.2 预警行改造

- 整行从 `<button>` 改为 `<div role="button" tabindex="0">`，保留点击查看详情与键盘 Enter/Space 触发。
- hover / 键盘聚焦时右侧出现两个动作按钮：**关注**（星标）与 **监控**（雷达）；已关注为实心星，已监控显示「监控中」且不可重复创建。
- 关注与监控调用 `/me/favorites`、`/me/monitors`；成功后按钮状态即时更新，失败走现有 toast。

### 4.3 报告与会话收藏

报告工作台每条报告、`/ask` 侧栏每个会话，在 hover / 聚焦时出现星标按钮，与个人中心同源同状态。

### 4.4 帮助中心 `/help`

- 左侧模块列表（驾驶舱、智能问数、洞察报告、经营诊断、数据资产、企业治理），右侧展示该模块「能做什么」+ 3 个示例问题 + 常见卡点。
- 顶栏「帮助中心」按钮按当前路由定位到对应模块；页面顶部提供跨模块搜索（按关键词过滤条目）。
- 内容写死在 `lib/helpContent.ts`，不接后端。

## 5. 错误处理

- 关注重复提交：后端幂等返回已存在记录，前端不报错。
- 监控重复创建：唯一约束冲突返回 `409`，前端提示「已存在同名监控」。
- 检查失败：写入 `failed`，个人中心显示失败原因，不抛出到调度器外层。
- Webhook 失败：只更新 `last_error`，站内记录不受影响。
- 数据源被删除：监控检查返回 `failed` 并提示「数据源不可用」，不自动删除监控。

## 6. 测试策略

- 后端：现有 885 项全绿；新增 `tests/test_favorites_monitor.py` 至少 12 项（关注幂等、删除、跨企业隔离、监控 CRUD、check 的 ok/changed/resolved/failed 四分支、Webhook 加密与脱敏、SSRF 拒绝、viewer 权限）。
- 前端：现有 306 项全绿；新增 `lib/favorites` 相关与个人中心组件测试。
- `npm run typecheck`、`npm run build` 通过。
- 浏览器实测：关注预警 → 个人中心可见 → 升级监控 → 立即检查 → 状态与历史正确 → 配置 Webhook 并测试推送（本地回声服务）。

## 7. 交付边界

代码与文档留在本地工作区，不提交、不推送、不同步生产；验收通过后再决定。

## 8. 实施顺序

1. 预警结构化字段（契约 + overview 生成）。
2. 迁移 `0040` + 模型 + 仓储。
3. `/me` 关注与监控接口（含立即检查）。
4. Webhook 服务与企业接口（加密、脱敏、SSRF、测试推送）。
5. 调度器接入监控重跑。
6. 前端个人中心与预警行交互。
7. 报告/会话收藏、帮助中心。
8. 测试、浏览器验收、清理测试数据。
