from __future__ import annotations

from pathlib import Path

import pytest
from contracts.datasources import SchemaColumnRead, SchemaSummaryRead, SchemaTableRead
from semantic.errors import SemanticCatalogNotFound
from semantic.loader import SemanticCatalogRegistry, load_catalog_directory

ROOT = Path(__file__).resolve().parents[1]
CATALOG_ROOT = ROOT / "semantic_catalogs"


def _schema(
    columns: list[str],
    *,
    table: str = "dataset",
    dialect: str = "duckdb",
) -> SchemaSummaryRead:
    return SchemaSummaryRead(
        datasource_id="ds_semantic",
        dialect=dialect,
        tables=[
            SchemaTableRead(
                name=table,
                columns=[
                    SchemaColumnRead(name=item, type="TEXT", nullable=True)
                    for item in columns
                ],
            )
        ],
    )


def test_loads_all_committed_catalogs() -> None:
    catalogs = load_catalog_directory(CATALOG_ROOT)

    assert {"chatbi_sales", "bank_marketing", "online_shoppers"} <= set(catalogs)
    assert catalogs["chatbi_sales"].metrics[0].certified is True


def test_matches_catalog_by_required_columns() -> None:
    registry = SemanticCatalogRegistry.from_directory(CATALOG_ROOT)

    sales = registry.match(
        _schema(
            [
                "order_date",
                "region",
                "channel",
                "order_amount",
                "gross_profit",
                "customer_segment",
                "payment_status",
            ]
        )
    )
    bank = registry.match(
        _schema(["subscribed_flag", "month_num", "job", "balance", "contact"])
    )
    online = registry.match(
        _schema(["purchased_flag", "month_num", "traffic_type", "visitor_type", "page_values"])
    )

    assert sales.id == "chatbi_sales"
    assert bank.id == "bank_marketing"
    assert online.id == "online_shoppers"


def test_unknown_schema_has_no_catalog() -> None:
    registry = SemanticCatalogRegistry.from_directory(CATALOG_ROOT)

    with pytest.raises(SemanticCatalogNotFound):
        registry.match(_schema(["foo", "bar"]))
