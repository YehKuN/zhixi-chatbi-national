from __future__ import annotations

from tests.test_datasources_and_gateway import unwrap, upload_csv

_SALES_CSV = (
    "order_id,order_date,region,city,customer_id,customer_name,product,"
    "customer_segment,channel,order_time,order_amount,cost_amount,gross_profit,"
    "payment_status,sales_rep\n"
    "o1,2026-10-02,华东,上海,c1,张三,产品A,标准客户,直销,10:00,100.00,60.00,40.00,已回款,李四\n"
    "o2,2026-10-03,华南,广州,c2,李四,产品A,标准客户,渠道,11:00,200.00,120.00,80.00,已回款,王五\n"
    "o3,2026-09-03,华东,上海,c1,张三,产品A,标准客户,直销,10:00,80.00,50.00,30.00,已回款,李四\n"
).encode()


def _ready(client) -> str:
    uploaded = upload_csv(client, _SALES_CSV, name="Semantic sales fixture")
    datasource_id = str(uploaded["id"])
    unwrap(client.patch(f"/datasources/{datasource_id}/mask-fields", json={"mask_fields": []}))
    return datasource_id


def test_semantic_catalog_compile_and_query(client) -> None:
    datasource_id = _ready(client)

    catalog = unwrap(client.get(f"/datasources/{datasource_id}/semantic/catalog"))
    assert catalog["catalog_id"] == "chatbi_sales"
    assert any(item["id"] == "sales_amount" for item in catalog["metrics"])

    parsed = unwrap(
        client.post(
            f"/datasources/{datasource_id}/semantic/parse",
            json={"question": "2026年10月各区域销售额排名"},
        )
    )
    assert parsed["matched"] is True
    assert parsed["query"]["metrics"] == ["sales_amount"]
    assert parsed["query"]["dimensions"] == ["region"]

    compiled = unwrap(
        client.post(
            f"/datasources/{datasource_id}/semantic/compile",
            json={"mql": parsed["query"]},
        )
    )
    assert "SUM" in compiled["sql"]
    assert compiled["explanation"]["metrics"][0]["name"] == "销售额"

    result = unwrap(
        client.post(
            f"/datasources/{datasource_id}/semantic/query",
            json={"mql": parsed["query"]},
        )
    )
    assert result["row_count"] == 2
    assert result["columns"] == ["sales_amount", "region"]
    assert result["rows"] == [["200.00", "华南"], ["100.00", "华东"]]
    assert result["audit_log_id"]
    assert result["catalog_id"] == "chatbi_sales"


def test_semantic_context_pack_api(client) -> None:
    datasource_id = _ready(client)

    pack = unwrap(
        client.post(
            f"/datasources/{datasource_id}/semantic/context",
            json={"question": "2026年10月各区域销售额排名", "max_tokens": 6000},
        )
    )

    assert pack["catalog_id"] == "chatbi_sales"
    assert pack["coverage"]["ready"] is True
    assert "metric" in pack["coverage"]["resolved_slots"]
    assert any(item["id"] == "metric:sales_amount" for item in pack["items"])
    assert pack["budget"]["used_tokens"] <= 6000


def test_semantic_parse_falls_back_for_diagnostic_question(client) -> None:
    datasource_id = _ready(client)

    parsed = unwrap(
        client.post(
            f"/datasources/{datasource_id}/semantic/parse",
            json={"question": "2026年10月销售额为什么下降"},
        )
    )

    assert parsed["matched"] is False
    assert parsed["query"] is None
