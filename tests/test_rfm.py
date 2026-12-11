"""Scoring and aggregation tests for RFM customer segmentation."""

import pandas as pd

from src.rfm import calculate_rfm, score_rfm, segment_summary


def test_quantile_scores_are_1_to_5_and_follow_metric_direction():
    frame = pd.DataFrame({
        "customer_id": ["c1", "c2", "c3", "c4", "c5"],
        "recency": [50, 40, 30, 20, 10],
        "frequency": [1, 2, 3, 4, 5],
        "monetary": [100, 200, 300, 400, 500],
    })

    result = score_rfm(frame).set_index("customer_id")

    assert result.loc["c1", "r_score"] == 1
    assert result.loc["c5", "r_score"] == 5
    assert result.loc["c1", "f_score"] == 1
    assert result.loc["c5", "f_score"] == 5
    assert result.loc["c1", "m_score"] == 1
    assert result.loc["c5", "m_score"] == 5
    assert result[["r_score", "f_score", "m_score"]].isin(range(1, 6)).all().all()


def test_tied_values_use_stable_rank_method_for_scoring():
    frame = pd.DataFrame({
        "customer_id": ["c3", "c1", "c5", "c2", "c4"],
        "recency": [10] * 5,
        "frequency": [2] * 5,
        "monetary": [30] * 5,
    })

    first = score_rfm(frame).set_index("customer_id").sort_index()
    second = score_rfm(frame.iloc[::-1]).set_index("customer_id").sort_index()

    pd.testing.assert_series_equal(first["r_score"], second["r_score"])
    pd.testing.assert_series_equal(first["f_score"], second["f_score"])
    pd.testing.assert_series_equal(first["m_score"], second["m_score"])
    assert set(first["r_score"]) == {1, 2, 3, 4, 5}


def test_calculate_rfm_uses_day_after_max_order_date_and_distinct_orders():
    sales = pd.DataFrame([
        {"order_id": "o1", "customer_id": "c1", "order_date": "2024-01-01", "revenue": 10, "is_valid_order": True},
        {"order_id": "o1", "customer_id": "c1", "order_date": "2024-01-01", "revenue": 5, "is_valid_order": True},
        {"order_id": "o2", "customer_id": "c1", "order_date": "2024-01-05", "revenue": 20, "is_valid_order": True},
        {"order_id": "o3", "customer_id": "c2", "order_date": "2024-01-03", "revenue": 30, "is_valid_order": True},
        {"order_id": "o4", "customer_id": "c3", "order_date": "2024-01-06", "revenue": 100, "is_valid_order": False},
    ])

    result = calculate_rfm(sales).set_index("customer_id")

    assert result.loc["c1", "recency"] == 1
    assert result.loc["c1", "frequency"] == 2
    assert result.loc["c1", "monetary"] == 35
    assert result.loc["c2", "recency"] == 3
    summary = segment_summary(result.reset_index())
    assert summary["customers"].sum() == 2
    assert summary["marketing_suggestion"].notna().all()
