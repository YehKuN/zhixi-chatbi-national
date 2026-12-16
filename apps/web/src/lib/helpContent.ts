export interface HelpEntry {
  module: string;
  path: string;
  summary: string;
  tasks: string[];
  samples: string[];
  pitfalls: string[];
}

/** 帮助中心内容：按一级模块组织，写在本地，不依赖后端。 */
export const HELP_ENTRIES: HelpEntry[] = [
  {
    module: "经营驾驶舱",
    path: "/workspace",
    summary: "一屏看清当前数据源的规模、趋势、分组结构与预警。",
    tasks: ["切换当前数据源后查看指标卡与趋势", "对预警点「关注」，稍后在个人中心回看", "把关注升级为监控，让系统定期检查"],
    samples: ["这份数据整体表现如何？", "6 月和 5 月相比转化率变化多少？", "哪个区域的表现最差？"],
    pitfalls: ["概览里的指标都来自当前数据源实时聚合，换数据源会整体变化", "预警最多展示 3 条，不是全部异常"],
  },
  {
    module: "智能问数",
    path: "/ask",
    summary: "用一句中文完成取数、分析与解释，每条回答都带证据链。",
    tasks: ["选中数据源后直接提问", "在回答下方查看数据来源与 SQL 审计", "点「基于此回答追问」引用上一条结论"],
    samples: ["对比 5 月和 10 月的购买转化率并给出图表", "按流量来源拆分转化率", "订单金额最高的前 10 条记录"],
    pitfalls: ["没有激活模型时只能看历史会话，无法发起新分析", "结论只覆盖本次只读查询命中的记录，不代表全量"],
  },
  {
    module: "洞察报告",
    path: "/reports",
    summary: "把一次分析固化成可分享的报告快照，并基于报告继续追问。",
    tasks: ["保存当前报告并复制只读分享链接", "基于报告继续追问", "导出最新报告为 Markdown"],
    samples: ["把这个结论按渠道再拆一层", "给我生成对应数据的饼图"],
    pitfalls: ["只能保存已完成的 Run", "分享链接是只读快照，不随数据变化更新"],
  },
  {
    module: "经营诊断",
    path: "/workspace?section=diagnosis",
    summary: "围绕一个可加总的指标，给出结论、贡献分解与可复核的验证。",
    tasks: ["用一句话问诊断，或手动选择指标与分组", "查看贡献分解与结论核对", "导出诊断 Markdown 或 CSV"],
    samples: ["2026 年 10 月营收环比为什么下降？按区域分析", "哪个渠道对下滑影响最大？"],
    pitfalls: ["只支持可加总的求和口径，比率类指标不能直接作为诊断目标", "结论是贡献与关联，不是因果证明"],
  },
  {
    module: "数据资产",
    path: "/datasources",
    summary: "接入数据源、确认遮蔽字段，并维护 DataLink 语义关系。",
    tasks: ["上传 CSV 或连接 MySQL 后等待检查完成", "确认遮蔽字段（空清单也算确认）", "在 DataLink 工作区维护关系与业务属性"],
    samples: ["这份订单数据里金额字段需要脱敏吗？"],
    pitfalls: ["未确认遮蔽字段的数据源不能用于分析", "DataLink 有未保存修改时，离开页面会弹确认"],
  },
  {
    module: "企业治理",
    path: "/enterprise",
    summary: "查看用量与配额，管理接口凭据、访问策略与自动任务。",
    tasks: ["查看本月分析次数与 Token 用量", "创建 API Key 供开放接口调用", "配置行级策略、指标授权与定时任务"],
    samples: ["怎么限制分析师只看华东的数据？"],
    pitfalls: ["API Key 只在创建时显示一次明文", "查看者可以浏览但不能导出审计或新建分析"],
  },
];

export function findHelpEntry(path: string): HelpEntry {
  const exact = HELP_ENTRIES.find((entry) => entry.path === path);
  if (exact !== undefined) return exact;
  const matched = HELP_ENTRIES.find((entry) => path.startsWith(entry.path.split("?")[0]));
  return matched ?? HELP_ENTRIES[0];
}

export function searchHelp(keyword: string): HelpEntry[] {
  const query = keyword.trim().toLowerCase();
  if (query === "") return HELP_ENTRIES;
  return HELP_ENTRIES.filter((entry) => {
    const haystack = [entry.module, entry.summary, ...entry.tasks, ...entry.samples, ...entry.pitfalls]
      .join(" ")
      .toLowerCase();
    return haystack.includes(query);
  });
}
