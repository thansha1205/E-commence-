"""Hand-made tests for first-period and repeat customer classification."""

import pandas as pd

from src.analysis.customers import (
    classify_customers_by_period,
    monthly_customer_metrics,
    repeat_purchase_metrics,
)


def tiny_sales():
    # c1's January order has two line items; c1 repeats in February.
    # c2 first appears in February. The cancelled March order is ignored.
    return pd.DataFrame([
        {"order_id": "o1", "customer_id": "c1", "order_date": "2024-01-05", "revenue": 10, "is_valid_order": True},
        {"order_id": "o1", "customer_id": "c1", "order_date": "2024-01-05", "revenue": 5, "is_valid_order": True},
        {"order_id": "o2", "customer_id": "c1", "order_date": "2024-02-02", "revenue": 20, "is_valid_order": True},
        {"order_id": "o3", "customer_id": "c2", "order_date": "2024-02-15", "revenue": 30, "is_valid_order": True},
        {"order_id": "o4", "customer_id": "c3", "order_date": "2024-03-01", "revenue": 100, "is_valid_order": False},
    ])


def test_classification_is_first_order_period_and_counts_customer_once_per_period():
    result = classify_customers_by_period(tiny_sales())

    c1 = result.loc[result["customer_id"].eq("c1")].set_index("period")
    assert c1.loc[pd.Period("2024-01", freq="M"), "customer_type"] == "new"
    assert c1.loc[pd.Period("2024-02", freq="M"), "customer_type"] == "repeat"
    assert c1.loc[pd.Period("2024-01", freq="M"), "orders"] == 1
    c2 = result.loc[result["customer_id"].eq("c2")].iloc[0]
    assert c2["customer_type"] == "new"
    assert len(result.loc[result["period"].eq(pd.Period("2024-02", freq="M"))]) == 2


def test_monthly_customer_metrics_separate_counts_revenue_and_rates():
    result = monthly_customer_metrics(tiny_sales())

    jan = result.loc[pd.Period("2024-01", freq="M")]
    feb = result.loc[pd.Period("2024-02", freq="M")]
    assert (jan["new_customers"], jan["repeat_customers"]) == (1, 0)
    assert jan["new_revenue"] == 15
    assert jan["new_revenue_share"] == 1
    assert (feb["new_customers"], feb["repeat_customers"]) == (1, 1)
    assert feb["new_revenue"] == 30
    assert feb["repeat_revenue"] == 20
    assert feb["repeat_purchase_rate"] == 0.5
    assert feb["average_orders_per_customer"] == 1
    assert result.loc[pd.Period("2024-03", freq="M"), "customers"] == 0


def test_overall_repeat_purchase_metrics():
    assert repeat_purchase_metrics(tiny_sales()) == {
        "customers": 2,
        "repeat_customers": 1,
        "orders": 3,
        "repeat_purchase_rate": 0.5,
        "average_orders_per_customer": 1.5,
    }
