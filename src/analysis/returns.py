"""Cancellation and return rates with associated revenue loss."""

from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go


CANCEL_STATUSES = {"cancelled", "canceled", "cancel"}
RETURN_STATUSES = {"returned", "return"}
FAILED_STATUSES = {"failed", "payment_failed", "payment failed"}
REGION_COLUMNS = {"state": ("state", "province", "region", "state_province"), "country": ("country", "country_name"), "city": ("city", "town", "municipality")}
CATEGORY_COLUMNS = ("category", "product_category", "category_name")
DATE_COLUMNS = ("order_date", "date", "order_timestamp")


def _column(data: pd.DataFrame, choices: tuple) -> Optional[str]:
    return next((name for name in choices if name in data.columns), None)


def _bool_values(values: pd.Series) -> pd.Series:
    """Normalize native and text-based boolean flags."""
    if pd.api.types.is_bool_dtype(values):
        return values.fillna(False)
    return values.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})


def _order_table(data: pd.DataFrame) -> pd.DataFrame:
    """Collapse rows to orders and classify cancellation/return states.

    The repository contains no PROJECT_DETAILS.md. The implemented rate
    definitions are: cancelled orders / non-failed orders, and returned orders
    / non-cancelled, non-failed orders. Revenue lost is the recorded order
    revenue attached to cancelled and returned orders, summed separately.
    """
    missing = {"order_id", "revenue"}.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required returns columns: {sorted(missing)}")
    if not any(name in data.columns for name in ("order_status", "is_cancelled", "is_returned")):
        raise ValueError("Returns analysis requires order_status or cancellation/return flags.")
    frame = data.loc[data["order_id"].notna()].copy()
    frame["_revenue"] = pd.to_numeric(frame["revenue"], errors="coerce").fillna(0.0)
    if "order_status" in frame.columns:
        status = frame["order_status"].astype("string").str.strip().str.casefold()
        frame["_cancelled"] = status.isin(CANCEL_STATUSES)
        frame["_returned"] = status.isin(RETURN_STATUSES)
        frame["_failed"] = status.isin(FAILED_STATUSES)
    else:
        frame["_cancelled"] = _bool_values(frame["is_cancelled"]) if "is_cancelled" in frame.columns else pd.Series(False, index=frame.index)
        frame["_returned"] = _bool_values(frame["is_returned"]) if "is_returned" in frame.columns else pd.Series(False, index=frame.index)
        frame["_failed"] = pd.Series(False, index=frame.index)
    aggregations = {
        "revenue": ("_revenue", "sum"),
        "is_cancelled": ("_cancelled", "max"),
        "is_returned": ("_returned", "max"),
        "is_failed": ("_failed", "max"),
    }
    date_col = _column(frame, DATE_COLUMNS)
    if date_col:
        frame["_date"] = pd.to_datetime(frame[date_col], errors="coerce")
        aggregations["order_date"] = ("_date", "min")
    for level, choices in REGION_COLUMNS.items():
        col = _column(frame, choices)
        if col:
            aggregations[level] = (col, "first")
    category_col = _column(frame, CATEGORY_COLUMNS)
    if category_col:
        aggregations["category"] = (category_col, "first")
    orders = frame.groupby("order_id", as_index=False, sort=False).agg(**aggregations)
    # Cancellation takes precedence if inconsistent source rows flag both.
    orders["is_returned"] = orders["is_returned"] & ~orders["is_cancelled"]
    orders["is_in_denominator"] = ~orders["is_failed"]
    orders["is_return_denominator"] = ~orders["is_failed"] & ~orders["is_cancelled"]
    orders["cancellation_revenue_lost"] = orders["revenue"].where(orders["is_cancelled"], 0.0)
    orders["return_revenue_lost"] = orders["revenue"].where(orders["is_returned"], 0.0)
    orders["revenue_lost"] = orders["cancellation_revenue_lost"] + orders["return_revenue_lost"]
    return orders


def _summarize(orders: pd.DataFrame, group: Optional[str] = None) -> pd.DataFrame:
    """Calculate rates and revenue loss overall or for a grouping column."""
    grouped = orders.groupby(group, dropna=False, sort=True) if group else [("Overall", orders)]
    rows = []
    for label, frame in grouped:
        denominator = int(frame["is_in_denominator"].sum())
        return_denominator = int(frame["is_return_denominator"].sum())
        cancelled = int(frame["is_cancelled"].sum())
        returned = int(frame["is_returned"].sum())
        row = {
            "orders": denominator,
            "cancelled_orders": cancelled,
            "returned_orders": returned,
            "cancellation_rate": cancelled / denominator if denominator else 0.0,
            "return_rate": returned / return_denominator if return_denominator else 0.0,
            "cancellation_revenue_lost": float(frame["cancellation_revenue_lost"].sum()),
            "return_revenue_lost": float(frame["return_revenue_lost"].sum()),
            "revenue_lost": float(frame["revenue_lost"].sum()),
        }
        if group:
            row[group] = label
        rows.append(row)
    result = pd.DataFrame(rows)
    columns = ([group] if group else []) + ["orders", "cancelled_orders", "returned_orders", "cancellation_rate", "return_rate", "cancellation_revenue_lost", "return_revenue_lost", "revenue_lost"]
    return result.reindex(columns=columns)


def overall_returns(data: pd.DataFrame) -> Dict[str, float | int]:
    """Return overall cancellation/return rates, counts, and lost revenue."""
    summary = _summarize(_order_table(data)).iloc[0].to_dict()
    return summary


def returns_by_month(data: pd.DataFrame) -> pd.DataFrame:
    """Return monthly cancellation and return rates and revenue loss."""
    orders = _order_table(data)
    if "order_date" not in orders.columns:
        raise ValueError("Monthly returns analysis requires an order date field.")
    orders["month"] = orders["order_date"].dt.to_period("M")
    orders = orders.loc[orders["month"].notna()]
    result = _summarize(orders, "month")
    return result.sort_values("month", kind="stable").reset_index(drop=True)


def returns_by_category(data: pd.DataFrame) -> pd.DataFrame:
    """Return cancellation and return metrics by available product category."""
    orders = _order_table(data)
    if "category" not in orders.columns:
        raise ValueError("Category returns analysis requires a category field.")
    return _summarize(orders, "category").sort_values("revenue_lost", ascending=False, kind="stable").reset_index(drop=True)


def returns_by_region(data: pd.DataFrame, level: str) -> pd.DataFrame:
    """Return cancellation and return metrics for an available geographic level."""
    orders = _order_table(data)
    if level not in REGION_COLUMNS or level not in orders.columns:
        raise ValueError(f"No {level!r} field is available for returns analysis.")
    return _summarize(orders, level).sort_values("revenue_lost", ascending=False, kind="stable").reset_index(drop=True)


def monthly_returns_chart(monthly: pd.DataFrame) -> go.Figure:
    """Create a monthly cancellation/return rate line chart."""
    fig = go.Figure()
    x = monthly["month"].astype(str)
    fig.add_trace(go.Scatter(x=x, y=monthly["cancellation_rate"] * 100, mode="lines+markers", name="Cancellation rate"))
    fig.add_trace(go.Scatter(x=x, y=monthly["return_rate"] * 100, mode="lines+markers", name="Return rate"))
    fig.update_layout(title="Cancellation and return rates by month", xaxis_title="Month", yaxis_title="Rate", yaxis_ticksuffix="%", hovermode="x unified")
    return fig


def revenue_lost_chart(monthly: pd.DataFrame) -> go.Figure:
    """Create monthly bars for revenue lost to cancellations and returns."""
    fig = go.Figure()
    x = monthly["month"].astype(str)
    fig.add_bar(x=x, y=monthly["cancellation_revenue_lost"], name="Cancellations")
    fig.add_bar(x=x, y=monthly["return_revenue_lost"], name="Returns")
    fig.update_layout(title="Revenue lost by month", xaxis_title="Month", yaxis_title="Revenue lost", barmode="stack", hovermode="x unified")
    return fig


def returns_insights(overall: Dict[str, float | int], monthly: pd.DataFrame, categories: pd.DataFrame, regions: Dict[str, pd.DataFrame]) -> List[str]:
    """Generate three concise findings about cancellations, returns, and loss."""
    findings = [f"Cancellation rate is {overall['cancellation_rate']:.1%} ({overall['cancelled_orders']:,} of {overall['orders']:,} non-failed orders); return rate is {overall['return_rate']:.1%} ({overall['returned_orders']:,} of eligible non-cancelled orders)."]
    findings.append(f"Recorded revenue lost totals {overall['revenue_lost']:,.2f}: {overall['cancellation_revenue_lost']:,.2f} from cancellations and {overall['return_revenue_lost']:,.2f} from returns.")
    candidates = []
    if not categories.empty:
        top = categories.iloc[0]
        candidates.append((float(top["revenue_lost"]), f"{top['category']} has the highest category revenue loss ({top['revenue_lost']:,.2f})."))
    for level, table in regions.items():
        if not table.empty:
            top = table.iloc[0]
            candidates.append((float(top["revenue_lost"]), f"{top[level]} has the highest {level} revenue loss ({top['revenue_lost']:,.2f})."))
    if not monthly.empty:
        peak = monthly.sort_values("revenue_lost", ascending=False, kind="stable").iloc[0]
        candidates.append((float(peak["revenue_lost"]), f"{peak['month']} had the highest monthly revenue loss ({peak['revenue_lost']:,.2f})."))
    findings.append(max(candidates, key=lambda item: item[0])[1] if candidates else "Monthly, category, and regional breakdowns are unavailable for this selection.")
    return findings


def analyze_returns(data: pd.DataFrame) -> Dict[str, object]:
    """Build overall and grouped metrics, charts, and three insights."""
    overall = overall_returns(data)
    monthly = returns_by_month(data) if _column(data, DATE_COLUMNS) else pd.DataFrame(columns=["month", "orders", "cancelled_orders", "returned_orders", "cancellation_rate", "return_rate", "cancellation_revenue_lost", "return_revenue_lost", "revenue_lost"])
    category_col = _column(data, CATEGORY_COLUMNS)
    categories = returns_by_category(data) if category_col else pd.DataFrame()
    regions = {}
    for level, choices in REGION_COLUMNS.items():
        if _column(data, choices):
            regions[level] = returns_by_region(data, level)
    return {
        "overall": overall,
        "monthly": monthly,
        "categories": categories,
        "regions": regions,
        "charts": {"monthly_rates": monthly_returns_chart(monthly), "revenue_lost": revenue_lost_chart(monthly)},
        "insights": returns_insights(overall, monthly, categories, regions),
    }
