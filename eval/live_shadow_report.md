# 真实运行 Shadow 观测报告

- 样本：8
- 路由精确率：100.00%
- 路由召回率：100.00%
- 回退准确率：100.00%
- 未观测到日志：0

| 问题 | 期望 | 观测 | 日志 |
| --- | --- | --- | --- |
| 5月各职业订阅转化率 | route | route | 1:07:52,303 INFO runtime.semantic_route Semantic route candidate run_id=run_20261208030752263043_0f4fa401f8c7 catalog=bank_marketing confidence=0.950 metrics=subscription_rate dimensions=job context_items=5 context_tokens=229 context_ready=True |
| 5月订阅转化率环比 | route | route | 1:07:52,402 INFO runtime.semantic_route Semantic route candidate run_id=run_20261208030752346760_233358c837ea catalog=bank_marketing confidence=0.850 metrics=subscription_rate dimensions= context_items=4 context_tokens=209 context_ready=True |
| 5月订阅转化率为什么下降 | fallback | fallback | 1:07:52,736 INFO runtime.semantic_route Semantic route skipped run_id=run_20261208030752687140_3d5d170ce73e reason=诊断或报告类问题交给 Agent/诊断引擎 |
| 5月贷款违约率是多少 | fallback | fallback | 1:07:52,832 INFO runtime.semantic_route Semantic route skipped run_id=run_20261208030752795634_d4773e0ba435 reason=未命中认证指标 |
| 6月各流量类型购买转化率 | route | route | 1:07:52,929 INFO runtime.semantic_route Semantic route candidate run_id=run_20261208030752891088_7f2de5d59444 catalog=online_shoppers confidence=0.950 metrics=conversion_rate dimensions=traffic_type context_items=5 context_tokens=269 context_ready=True |
| 6月按周末看购买转化率 | route | route | 1:07:53,058 INFO runtime.semantic_route Semantic route candidate run_id=run_20261208030753012354_0145e49437d1 catalog=online_shoppers confidence=0.950 metrics=conversion_rate dimensions=weekend_flag context_items=5 context_tokens=266 context_ready=True |
| 6月购买转化率为什么下降 | fallback | fallback | 1:07:53,160 INFO runtime.semantic_route Semantic route skipped run_id=run_20261208030753119900_7fe74d1b0755 reason=诊断或报告类问题交给 Agent/诊断引擎 |
| 6月客单价是多少 | fallback | fallback | 1:07:53,262 INFO runtime.semantic_route Semantic route skipped run_id=run_20261208030753207112_e99243942de9 reason=未命中认证指标 |
