"""生成企业销售与回款经营演示数据（2026-01 ~ 2026-11，确定性可复现）。

设计目标：
- 体量：约 6100 笔订单、560 家客户、11 个月，足以支撑全量聚合与诊断测试；
- 结构：同时命中 chatbi_sales 认证语义目录与诊断/驾驶舱/财务分析所需字段；
- 分布：区域、渠道、产品线、客户分层、回款状态按真实 B2B 业务的偏态与季节性配额分配；
- 场景信号：11 月整体营收与费用环比上升、东北区域营收环比明显下滑、行业合作渠道与
  销售预测模块放量、东北与渠道代理回款达成率偏低，用于展示驾驶舱预警、经营诊断、
  异常雷达、情景模拟、财务分析与个人中心监控。

用法：python tools/generate_enterprise_dataset.py
输出：data/demo/enterprise_sales_2026.csv
"""

from __future__ import annotations

import csv
import datetime as dt
import math
import random
from collections import defaultdict
from pathlib import Path

SEED = 20261221
OUTPUT = Path(__file__).resolve().parents[1] / "data" / "demo" / "enterprise_sales_2026.csv"
YEAR = 2026
LAST_MONTH = 11
CUSTOMER_COUNT = 560

# 月度订单量配额：2 月春节最低，6 月年中冲刺，11 月年末冲刺
MONTH_TOTALS = {
    1: 540,
    2: 380,
    3: 600,
    4: 570,
    5: 585,
    6: 650,
    7: 515,
    8: 540,
    9: 615,
    10: 545,
    11: 640,
}

REGION_WEIGHTS = {
    "华东": 0.30,
    "华南": 0.19,
    "华北": 0.17,
    "西南": 0.12,
    "华中": 0.12,
    "东北": 0.10,
}
CITIES = {
    "华东": [
        ("上海", 30),
        ("杭州", 20),
        ("苏州", 16),
        ("南京", 14),
        ("宁波", 10),
        ("合肥", 6),
        ("无锡", 4),
    ],
    "华南": [("深圳", 30), ("广州", 24), ("厦门", 14), ("福州", 12), ("东莞", 12), ("南宁", 8)],
    "华北": [("北京", 34), ("天津", 18), ("青岛", 16), ("济南", 14), ("石家庄", 10), ("太原", 8)],
    "西南": [("成都", 34), ("重庆", 30), ("昆明", 16), ("贵阳", 12), ("绵阳", 8)],
    "华中": [("武汉", 32), ("郑州", 24), ("长沙", 22), ("南昌", 14), ("宜昌", 8)],
    "东北": [("沈阳", 28), ("大连", 26), ("长春", 20), ("哈尔滨", 18), ("鞍山", 8)],
}
SEGMENTS = {"战略客户": 0.09, "重点客户": 0.20, "成长客户": 0.31, "标准客户": 0.40}
SEGMENT_FACTOR = {"战略客户": 1.9, "重点客户": 1.35, "成长客户": 1.0, "标准客户": 0.72}
INDUSTRIES = {
    "制造业": 0.26,
    "零售商贸": 0.19,
    "医疗健康": 0.12,
    "教育服务": 0.10,
    "物流供应链": 0.14,
    "金融科技": 0.19,
}
# 产品线: 权重、基准客单、成本率
PRODUCTS = {
    "基础版订阅": (0.30, 9800.0, 0.28),
    "智能分析平台": (0.24, 52000.0, 0.32),
    "销售预测模块": (0.18, 30000.0, 0.38),
    "数据治理服务": (0.17, 38000.0, 0.46),
    "行业解决方案": (0.11, 118000.0, 0.42),
}
CHANNELS = {"直销": 0.38, "渠道代理": 0.27, "线上推广": 0.20, "行业合作": 0.15}
CHANNEL_EXPENSE = {"直销": 0.135, "渠道代理": 0.075, "线上推广": 0.105, "行业合作": 0.11}

# 月度业务结构调整：10 月东北有大单、行业合作偏低；11 月东北回落、行业合作放量、销售预测模块走强
REGION_MONTH = {
    10: {"东北": 1.18},
    11: {"东北": 0.715, "华东": 1.015, "华南": 0.922, "华北": 0.952, "西南": 0.709, "华中": 0.773},
}
CHANNEL_MONTH = {
    10: {"行业合作": 0.95},
    11: {"行业合作": 0.923, "渠道代理": 0.865, "线上推广": 0.901, "直销": 0.814},
}
PRODUCT_MONTH = {
    10: {"销售预测模块": 0.98},
    11: {
        "销售预测模块": 0.961,
        "基础版订阅": 0.675,
        "智能分析平台": 0.836,
        "数据治理服务": 0.868,
        "行业解决方案": 0.917,
    },
}
# 年末市场与差旅投入上升，造成费用环比抬升
EXPENSE_MONTH = {11: 1.10}

BRANDS = [
    "恒远",
    "博雅",
    "启明",
    "瑞丰",
    "嘉禾",
    "远航",
    "智联",
    "华信",
    "鼎盛",
    "云帆",
    "天成",
    "安泰",
    "新元",
    "盛邦",
    "锐新",
    "中科",
    "联创",
    "宏图",
    "明德",
    "朗润",
    "新程",
    "国瑞",
    "汇通",
    "荣泰",
    "德胜",
    "凯旋",
    "卓信",
    "睿达",
    "广源",
    "联信",
    "信诚",
    "景行",
    "泰和",
    "兴华",
    "海川",
    "天泽",
    "正弘",
    "嘉泰",
    "沃德",
    "骏达",
]
NOUNS = [
    "科技",
    "智能",
    "信息技术",
    "数据服务",
    "供应链",
    "制造",
    "商贸",
    "医疗器械",
    "教育",
    "物流",
    "新能源",
    "工业自动化",
]
SUFFIXES = ["有限公司", "股份有限公司"]
REPS = [
    "林安",
    "周宁",
    "沈言",
    "顾晨",
    "白露",
    "许衡",
    "孙子墨",
    "高远",
    "陆遥",
    "何岚",
    "秦朗",
    "江枫",
]


def weighted(
    rng: random.Random, weights: dict[str, float], multipliers: dict[str, float] | None = None
) -> str:
    adjusted = {key: value * (multipliers or {}).get(key, 1.0) for key, value in weights.items()}
    keys = list(adjusted)
    return rng.choices(keys, weights=[adjusted[key] for key in keys], k=1)[0]


def allocate(
    total: int, weights: dict[str, float], multipliers: dict[str, float] | None = None
) -> list[str]:
    """按权重把 total 精确配额到各组（最大余额法），避免小样本随机波动。"""

    adjusted = {key: value * (multipliers or {}).get(key, 1.0) for key, value in weights.items()}
    pool = sum(adjusted.values())
    raw = {key: total * value / pool for key, value in adjusted.items()}
    counts = {key: int(math.floor(value)) for key, value in raw.items()}
    remainder = total - sum(counts.values())
    for key in sorted(raw, key=lambda item: raw[item] - counts[item], reverse=True)[:remainder]:
        counts[key] += 1
    return [key for key, count in counts.items() for _ in range(count)]


def build_customers(rng: random.Random) -> dict[str, list[dict[str, object]]]:
    by_region: dict[str, list[dict[str, object]]] = defaultdict(list)
    used_names: set[str] = set()
    for index in range(1, CUSTOMER_COUNT + 1):
        region = weighted(rng, REGION_WEIGHTS)
        city, _ = rng.choices(
            CITIES[region], weights=[weight for _, weight in CITIES[region]], k=1
        )[0]
        segment = weighted(rng, SEGMENTS)
        industry = weighted(rng, INDUSTRIES)
        while True:
            brand = rng.choice(BRANDS)
            noun = rng.choice(NOUNS)
            suffix = rng.choice(SUFFIXES)
            name = f"{city}{brand}{noun}{suffix}"
            if name not in used_names:
                used_names.add(name)
                break
        by_region[region].append(
            {
                "id": f"CUST-{index:04d}",
                "name": name,
                "city": city,
                "segment": segment,
                "industry": industry,
                "rep": rng.choice(REPS),
                "activity": SEGMENT_FACTOR[segment],
            }
        )
    return by_region


def payment_weights(region: str, channel: str, segment: str, month: int) -> list[float]:
    # 基准：已回款 / 部分回款 / 未回款
    paid, partial, unpaid = 0.82, 0.11, 0.07
    if region == "东北":
        paid, partial, unpaid = paid - 0.12, partial + 0.05, unpaid + 0.07
    elif region == "华中":
        paid, partial, unpaid = paid - 0.04, partial + 0.02, unpaid + 0.02
    elif region == "华东":
        paid, partial, unpaid = paid + 0.04, partial - 0.02, unpaid - 0.02
    elif region == "西南":
        paid, partial, unpaid = paid - 0.03, partial + 0.02, unpaid + 0.01
    if channel == "渠道代理":
        paid, partial, unpaid = paid - 0.07, partial + 0.05, unpaid + 0.02
    elif channel == "直销":
        paid, partial, unpaid = paid + 0.03, partial - 0.02, unpaid - 0.01
    elif channel == "行业合作":
        paid, partial, unpaid = paid + 0.02, partial, unpaid - 0.02
    if segment == "战略客户":
        paid, partial, unpaid = paid + 0.04, partial - 0.02, unpaid - 0.02
    elif segment == "标准客户":
        paid, partial, unpaid = paid - 0.05, partial + 0.03, unpaid + 0.02
    if month == 11:
        # 年末开票集中，账期内暂未回款的订单增多
        paid, partial, unpaid = paid - 0.06, partial + 0.04, unpaid + 0.02
    return [max(0.005, paid), max(0.005, partial), max(0.005, unpaid)]


def month_days(rng: random.Random, month: int, total: int) -> list[dt.date]:
    """把月度订单配额按工作日权重分配到每天。"""

    days: list[tuple[dt.date, float]] = []
    cursor = dt.date(YEAR, month, 1)
    while cursor.month == month:
        weekday = cursor.weekday()
        base = 1.05 if weekday <= 3 else 1.0 if weekday == 4 else 0.55 if weekday == 5 else 0.5
        days.append((cursor, base * rng.uniform(0.82, 1.2)))
        cursor += dt.timedelta(days=1)
    pool = sum(weight for _, weight in days)
    raw = [(day, total * weight / pool) for day, weight in days]
    counts = {day: int(math.floor(value)) for day, value in raw}
    remainder = total - sum(counts.values())
    for day, _ in sorted(raw, key=lambda item: item[1] - counts[item[0]], reverse=True)[:remainder]:
        counts[day] += 1
    result: list[dt.date] = []
    for day, _ in days:
        result.extend([day] * counts[day])
    rng.shuffle(result)
    return result


def main() -> None:
    rng = random.Random(SEED)
    customers = build_customers(rng)
    rows: list[list[object]] = []
    order_seq = 0
    for month in range(1, LAST_MONTH + 1):
        total = MONTH_TOTALS[month]
        days = month_days(rng, month, total)
        regions = allocate(total, REGION_WEIGHTS, REGION_MONTH.get(month))
        channels = allocate(total, CHANNELS, CHANNEL_MONTH.get(month))
        products = allocate(
            total, {name: value[0] for name, value in PRODUCTS.items()}, PRODUCT_MONTH.get(month)
        )
        rng.shuffle(regions)
        rng.shuffle(channels)
        rng.shuffle(products)

        for index in range(total):
            day = days[index]
            region = regions[index]
            channel = channels[index]
            product = products[index]
            pool = customers[region]
            customer = rng.choices(pool, weights=[float(item["activity"]) for item in pool], k=1)[0]
            segment = str(customer["segment"])
            _, base_price, cost_ratio = PRODUCTS[product]

            list_price = base_price * SEGMENT_FACTOR[segment] * math.exp(rng.gauss(0, 0.30))
            if product in {"智能分析平台", "数据治理服务", "行业解决方案"} and rng.random() < 0.06:
                list_price *= rng.uniform(1.35, 1.85)
            roll = rng.random()
            if roll < 0.012 and product in {"数据治理服务", "行业解决方案"}:
                discount = rng.uniform(0.44, 0.56)  # 重交付项目的战略折让，可能出现负净利
            elif roll < 0.025:
                discount = rng.uniform(0.55, 0.68)  # 战略折让
            elif roll < 0.105:
                discount = rng.uniform(0.82, 0.9)  # 渠道促销
            else:
                discount = 1.0
            order_amount = round(list_price * discount, 2)
            cost_amount = round(list_price * cost_ratio * rng.uniform(0.92, 1.08), 2)
            expense_ratio = (
                CHANNEL_EXPENSE[channel] * rng.uniform(0.82, 1.18) * EXPENSE_MONTH.get(month, 1.0)
            )
            expense_amount = round(order_amount * expense_ratio, 2)
            gross_profit = round(order_amount - cost_amount, 2)
            net_profit = round(gross_profit - expense_amount, 2)

            payment = rng.choices(
                ["已回款", "部分回款", "未回款"],
                weights=payment_weights(region, channel, segment, month),
                k=1,
            )[0]
            paid_flag = 1 if payment == "已回款" else 0

            city = str(customer["city"])
            industry = str(customer["industry"])
            rep = str(customer["rep"])
            if rng.random() < 0.0025:
                rep = ""
            if rng.random() < 0.002:
                city = ""
            if rng.random() < 0.001:
                industry = ""

            order_seq += 1
            rows.append(
                [
                    f"SO-{day:%Y%m%d}-{order_seq:05d}",
                    day.isoformat(),
                    f"{YEAR:04d}-{month:02d}",
                    month,
                    region,
                    city,
                    customer["id"],
                    customer["name"],
                    segment,
                    industry,
                    product,
                    channel,
                    payment,
                    paid_flag,
                    order_amount,
                    cost_amount,
                    expense_amount,
                    gross_profit,
                    net_profit,
                    rep,
                ]
            )

    header = [
        "order_id",
        "order_date",
        "month",
        "month_num",
        "region",
        "city",
        "customer_id",
        "customer_name",
        "customer_segment",
        "industry",
        "product",
        "channel",
        "payment_status",
        "paid_flag",
        "order_amount",
        "cost_amount",
        "expense_amount",
        "gross_profit",
        "net_profit",
        "sales_rep",
    ]
    with OUTPUT.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)

    # ---- 输出分布摘要，便于核对数据是否覆盖各场景 ----
    def total(items: list[list[object]], index: int) -> float:
        return sum(float(item[index]) for item in items)

    by_month: dict[int, list[list[object]]] = defaultdict(list)
    by_region: dict[str, list[list[object]]] = defaultdict(list)
    by_channel: dict[str, list[list[object]]] = defaultdict(list)
    by_product: dict[str, list[list[object]]] = defaultdict(list)
    for item in rows:
        by_month[int(item[3])].append(item)
        by_region[str(item[4])].append(item)
        by_channel[str(item[11])].append(item)
        by_product[str(item[10])].append(item)

    def mom(group: list[list[object]], index: int = 14) -> float:
        oct_v = sum(float(item[index]) for item in group if item[3] == 10)
        nov_v = sum(float(item[index]) for item in group if item[3] == 11)
        return (nov_v - oct_v) / oct_v * 100 if oct_v else 0.0

    print(f"rows={len(rows)} customers={sum(len(v) for v in customers.values())} output={OUTPUT}")
    print(
        f"total revenue={total(rows, 14):,.0f} "
        f"gross_profit={total(rows, 17):,.0f} net_profit={total(rows, 18):,.0f}"
    )
    negative_net = sum(1 for item in rows if float(item[18]) < 0)
    print(f"paid rate={total(rows, 13) / len(rows) * 100:.1f}% negative_net_orders={negative_net}")
    print("monthly rows:", {m: len(v) for m, v in sorted(by_month.items())})
    print(
        "monthly revenue(万):",
        {m: round(total(v, 14) / 10000, 1) for m, v in sorted(by_month.items())},
    )
    print(f"overall Nov vs Oct revenue: {mom(rows):+.1f}%")
    cost_mom = total(by_month[11], 15) / total(by_month[10], 15) * 100 - 100
    expense_mom = total(by_month[11], 16) / total(by_month[10], 16) * 100 - 100
    print(f"overall Nov vs Oct cost: {cost_mom:+.1f}%")
    print(f"overall Nov vs Oct expense: {expense_mom:+.1f}%")
    print(
        f"overall Nov vs Oct gross_profit: {mom(rows, 17):+.1f}% net_profit: {mom(rows, 18):+.1f}%"
    )
    print(
        "region share:",
        {
            k: round(total(v, 14) / total(rows, 14) * 100, 1)
            for k, v in sorted(by_region.items(), key=lambda kv: -total(kv[1], 14))
        },
    )
    print("region Nov vs Oct:", {k: round(mom(v), 1) for k, v in sorted(by_region.items())})
    print("channel Nov vs Oct:", {k: round(mom(v), 1) for k, v in sorted(by_channel.items())})
    print("product Nov vs Oct:", {k: round(mom(v), 1) for k, v in sorted(by_product.items())})
    paid_by_region = {
        k: round(sum(float(item[13]) for item in v) / len(v) * 100, 1)
        for k, v in sorted(by_region.items())
    }
    print("paid rate by region:", paid_by_region)
    missing = sum(1 for item in rows for cell in item if cell == "")
    print(f"missing cells={missing}")


if __name__ == "__main__":
    main()
