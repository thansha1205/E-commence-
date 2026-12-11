"""Dashboard filter edge cases use the same filter helper as every page."""

import pandas as pd
import pytest

from src.dashboard import dashboard_analysis, filter_options, filter_sales


@pytest.fixture
def sales():
    return pd.DataFrame([
        {"order_id": "o1", "customer_id": "c1", "order_date": "2024-01-01", "category": "Books", "state": "CA", "revenue": 10, "is_valid_order": True},
        {"order_id": "o2", "customer_id": "c2", "order_date": "2024-01-02", "category": "Games", "state": "NY", "revenue": 20, "is_valid_order": True},
    ])


def test_single_day_filter_is_inclusive(sales):
    result = filter_sales(sales, (pd.Timestamp("2024-01-01").date(), pd.Timestamp("2024-01-01").date()))
    assert result["order_id"].tolist() == ["o1"]


def test_one_category_and_region_filter(sales):
    result = filter_sales(sales, selected_categories=["Games"], region_level="state", selected_regions=["NY"])
    assert result["order_id"].tolist() == ["o2"]
    assert filter_options(sales)["categories"] == ["Books", "Games"]


def test_no_matching_rows_and_empty_frame_are_handled(sales):
    result = filter_sales(sales, selected_categories=["Missing category"])
    assert result.empty
    assert dashboard_analysis(result) == {"empty": True}

