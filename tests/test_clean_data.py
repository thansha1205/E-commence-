"""Regression tests for core cleaning rules."""

import pandas as pd

from src.clean_data import clean_table


def test_removes_exact_and_duplicate_order_lines():
    source = pd.DataFrame(
        [
            {"order_id": "o1", "order_item_id": 1, "product_id": "p1", "quantity": 1, "unit_price": 10},
            {"order_id": "o1", "order_item_id": 1, "product_id": "p1", "quantity": 1, "unit_price": 10},
            {"order_id": "o1", "order_item_id": 1, "product_id": "p2", "quantity": 2, "unit_price": 5},
            {"order_id": "o1", "order_item_id": 2, "product_id": "p1", "quantity": 1, "unit_price": 10},
        ]
    )

    result = clean_table(source, "items")

    assert not result.cleaned.duplicated().any()
    assert not result.cleaned.duplicated(["order_id", "order_item_id"]).any()
    assert len(result.cleaned) == 2


def test_missing_key_rows_are_preserved_in_quarantine():
    source = pd.DataFrame(
        [
            {"order_id": "o1", "product_id": "p1"},
            {"order_id": None, "product_id": "p2"},
        ]
    )

    result = clean_table(source, "items")

    assert result.cleaned[["order_id", "product_id"]].notna().all().all()
    assert len(result.quarantined) == 1
    assert "order_id" in result.quarantined.loc[0, "_quarantine_reason"]


def test_date_columns_are_datetime_after_cleaning():
    source = pd.DataFrame(
        {
            "order_id": ["o1", "o2"],
            "order_date": ["2024-01-02", "03/01/2024"],
            "delivery_date": ["2024-01-04", "2024-01-06"],
        }
    )

    result = clean_table(source, "orders")

    assert pd.api.types.is_datetime64_any_dtype(result.cleaned["order_date"])
    assert pd.api.types.is_datetime64_any_dtype(result.cleaned["delivery_date"])

