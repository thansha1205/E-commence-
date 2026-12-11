"""Hand-checkable regression tests for core sales KPIs."""

import pandas as pd
import pytest

from src.kpis import (
    average_order_value,
    calculate_kpis,
    total_customers,
    total_orders,
    total_revenue,
)


@pytest.fixture
def sample_sales():
    # Valid revenue: order o1 = 18 + 5 = 23; order o2 = 9; total = 32.
    # The cancelled order's 100 revenue must not be included.
    return pd.DataFrame(
        [
            {"order_id": "o1", "customer_id": "c1", "is_valid_order": True, "revenue": 18.0, "order_month": "2024-01"},
            {"order_id": "o1", "customer_id": "c1", "is_valid_order": True, "revenue": 5.0, "order_month": "2024-01"},
            {"order_id": "o2", "customer_id": "c2", "is_valid_order": True, "revenue": 9.0, "order_month": "2024-02"},
            {"order_id": "o3", "customer_id": "c3", "is_valid_order": False, "revenue": 100.0, "order_month": "2024-02"},
        ]
    )


def test_core_kpis_use_valid_orders_and_unique_ids(sample_sales):
    assert total_revenue(sample_sales) == 32.0
    assert total_orders(sample_sales) == 2
    assert total_customers(sample_sales) == 2
    assert average_order_value(sample_sales) == 16.0
    assert calculate_kpis(sample_sales) == {
        "total_revenue": 32.0,
        "total_orders": 2,
        "total_customers": 2,
        "average_order_value": 16.0,
    }


def test_kpis_accept_a_pre_filtered_dataframe(sample_sales):
    february = sample_sales.loc[sample_sales["order_month"] == "2024-02"]

    assert total_revenue(february) == 9.0
    assert total_orders(february) == 1
    assert total_customers(february) == 1
    assert average_order_value(february) == 9.0


def test_status_fallback_excludes_cancelled_returned_and_failed():
    data = pd.DataFrame(
        {
            "order_id": ["o1", "o2", "o3", "o4"],
            "customer_id": ["c1", "c2", "c3", "c4"],
            "order_status": ["delivered", "cancelled", "returned", "failed"],
            "revenue": [12.0, 20.0, 30.0, 40.0],
        }
    )

    assert total_revenue(data) == 12.0
    assert total_orders(data) == 1
    assert total_customers(data) == 1

