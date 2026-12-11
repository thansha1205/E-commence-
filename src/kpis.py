"""Core e-commerce KPIs, calculated on valid orders only.

Functions accept an already filtered DataFrame, so dashboard or notebook filters
can be applied by the caller before calculating the KPIs.
"""

from typing import Dict

import pandas as pd


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}


def _valid_rows(data: pd.DataFrame) -> pd.DataFrame:
    """Return rows marked valid, using status as a fallback when necessary."""
    if "is_valid_order" in data.columns:
        values = data["is_valid_order"]
        if pd.api.types.is_bool_dtype(values):
            mask = values.fillna(False)
        else:
            mask = values.astype("string").str.strip().str.lower().isin({"true", "1", "yes", "y"})
        return data.loc[mask]
    if "order_status" in data.columns:
        statuses = data["order_status"].astype("string").str.strip().str.casefold()
        return data.loc[statuses.notna() & ~statuses.isin(INVALID_ORDER_STATUSES)]
    raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")


def total_revenue(data: pd.DataFrame) -> float:
    """Sum ``revenue`` across valid orders; revenue is quantity × net unit price.

    The input may already be filtered (for example by date/category/region).
    Missing row revenues are skipped, matching pandas' sum behavior. An empty
    valid-order selection returns 0.0.
    """
    if "revenue" not in data.columns:
        raise ValueError("DataFrame must contain the cleaned 'revenue' column.")
    valid = _valid_rows(data)
    revenue = pd.to_numeric(valid["revenue"], errors="coerce")
    if valid.empty:
        return 0.0
    if revenue.notna().sum() == 0:
        raise ValueError("No numeric revenue is available for valid orders.")
    return float(revenue.sum())


def total_orders(data: pd.DataFrame) -> int:
    """Count unique non-null order IDs among valid orders."""
    if "order_id" not in data.columns:
        raise ValueError("DataFrame must contain the cleaned 'order_id' column.")
    return int(_valid_rows(data)["order_id"].nunique(dropna=True))


def total_customers(data: pd.DataFrame) -> int:
    """Count unique non-null customer IDs with at least one valid order."""
    if "customer_id" not in data.columns:
        raise ValueError("DataFrame must contain the cleaned 'customer_id' column.")
    return int(_valid_rows(data)["customer_id"].nunique(dropna=True))


def average_order_value(data: pd.DataFrame) -> float:
    """Return valid-order revenue divided by unique valid orders; zero if none."""
    orders = total_orders(data)
    return total_revenue(data) / orders if orders else 0.0


def calculate_kpis(data: pd.DataFrame) -> Dict[str, float | int]:
    """Return revenue, orders, customers, and AOV for a cleaned/filtered frame."""
    revenue = total_revenue(data)
    orders = total_orders(data)
    customers = total_customers(data)
    return {
        "total_revenue": revenue,
        "total_orders": orders,
        "total_customers": customers,
        "average_order_value": revenue / orders if orders else 0.0,
    }
