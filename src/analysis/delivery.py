"""Delivery duration, regional/category performance, lateness, and review links."""

from typing import Dict, List, Optional

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
ORDER_DATE_COLUMNS = ("order_date", "date", "order_timestamp")
DELIVERY_DATE_COLUMNS = ("delivery_date", "delivered_date", "actual_delivery_date", "delivered_at")
ESTIMATE_DATE_COLUMNS = ("estimated_delivery_date", "estimated_date", "delivery_estimate", "estimated_delivery", "promised_date", "expected_delivery_date")
REVIEW_COLUMNS = ("review_score", "rating", "review_rating", "score", "customer_rating")
REGION_COLUMNS = {"state": ("state", "province", "region", "state_province"), "country": ("country", "country_name"), "city": ("city", "town", "municipality")}
CATEGORY_COLUMNS = ("category", "product_category", "category_name")
DELIVERY_BUCKETS = [0, 3, 7, 14, 30, float("inf")]
DELIVERY_LABELS = ["0–3 days", "4–7 days", "8–14 days", "15–30 days", "31+ days"]


def _column(frame: pd.DataFrame, candidates: tuple) -> Optional[str]:
    return next((column for column in candidates if column in frame.columns), None)


def _orders(data: pd.DataFrame) -> pd.DataFrame:
    """Return one row per valid order with derived delivery and review fields."""
    if "order_id" not in data.columns:
        raise ValueError("Delivery analysis requires an order_id column.")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask & data["order_id"].notna()].copy()
    order_date_col = _column(frame, ORDER_DATE_COLUMNS)
    delivery_date_col = _column(frame, DELIVERY_DATE_COLUMNS)
    if order_date_col is None or delivery_date_col is None:
        raise ValueError("Delivery analysis requires order and actual delivery date columns.")
    frame["_order_date"] = pd.to_datetime(frame[order_date_col], errors="coerce")
    frame["_delivery_date"] = pd.to_datetime(frame[delivery_date_col], errors="coerce")
    estimate_col = _column(frame, ESTIMATE_DATE_COLUMNS)
    if estimate_col:
        frame["_estimated_date"] = pd.to_datetime(frame[estimate_col], errors="coerce")
    review_col = _column(frame, REVIEW_COLUMNS)
    if review_col:
        frame["_review_score"] = pd.to_numeric(frame[review_col], errors="coerce")
    # Use the first non-null order-level values to avoid duplicate line items
    # multiplying distribution counts and overall late/review rates.
    aggregations = {
        "order_date": ("_order_date", "min"),
        "delivery_date": ("_delivery_date", "min"),
    }
    if estimate_col:
        aggregations["estimated_date"] = ("_estimated_date", "min")
    if review_col:
        aggregations["review_score"] = ("_review_score", "mean")
    for level, choices in REGION_COLUMNS.items():
        col = _column(frame, choices)
        if col:
            aggregations[level] = (col, "first")
    category_col = _column(frame, CATEGORY_COLUMNS)
    if category_col:
        aggregations["category"] = (category_col, "first")
    orders = frame.groupby("order_id", as_index=False, sort=False).agg(**aggregations)
    orders["delivery_days"] = (orders["delivery_date"] - orders["order_date"]).dt.total_seconds() / 86400
    orders.loc[orders["delivery_days"] < 0, "delivery_days"] = pd.NA
    if estimate_col:
        orders["is_late"] = orders["delivery_date"].gt(orders["estimated_date"]).astype("boolean")
        orders.loc[orders["delivery_date"].isna() | orders["estimated_date"].isna(), "is_late"] = pd.NA
    return orders


def delivery_distribution(data: pd.DataFrame) -> pd.DataFrame:
    """Return order counts and shares in standard delivery-day buckets."""
    orders = _orders(data)
    days = orders["delivery_days"].dropna()
    if days.empty:
        return pd.DataFrame({"delivery_bucket": DELIVERY_LABELS, "orders": [0] * len(DELIVERY_LABELS), "share": [0.0] * len(DELIVERY_LABELS)})
    buckets = pd.cut(days, bins=DELIVERY_BUCKETS, labels=DELIVERY_LABELS, include_lowest=True, right=True)
    counts = buckets.value_counts(sort=False).reindex(DELIVERY_LABELS, fill_value=0)
    return pd.DataFrame({"delivery_bucket": DELIVERY_LABELS, "orders": counts.to_numpy(), "share": counts.div(len(days)).to_numpy()})


def average_delivery_by(data: pd.DataFrame, level: str) -> pd.DataFrame:
    """Return mean delivery days and order count by region or category."""
    orders = _orders(data)
    if level == "category":
        source_category = _column(data, CATEGORY_COLUMNS)
        if source_category is None:
            raise ValueError("No 'category' field is available for delivery analysis.")
        order_categories = data.loc[data["order_id"].isin(orders["order_id"]), ["order_id", source_category]].dropna().drop_duplicates()
        eligible = orders[["order_id", "delivery_days"]].merge(order_categories, on="order_id", how="inner")
        eligible = eligible.dropna(subset=["delivery_days", source_category])
        result = eligible.groupby(source_category, as_index=False).agg(average_delivery_days=("delivery_days", "mean"), orders=("order_id", "nunique"))
        result = result.rename(columns={source_category: "category"})
        return result.sort_values(["average_delivery_days", "category"], ascending=[True, True], kind="stable").reset_index(drop=True)
    else:
        column = level if level in orders.columns else None
    if column is None:
        raise ValueError(f"No {level!r} field is available for delivery analysis.")
    eligible = orders.dropna(subset=["delivery_days", column]).copy()
    result = eligible.groupby(column, as_index=False).agg(average_delivery_days=("delivery_days", "mean"), orders=("order_id", "nunique"))
    return result.sort_values(["average_delivery_days", column], ascending=[True, True], kind="stable").reset_index(drop=True)


def late_delivery_metrics(data: pd.DataFrame) -> Dict[str, object]:
    """Return late-delivery share overall and by available region when estimates exist."""
    orders = _orders(data)
    if "is_late" not in orders.columns:
        return {"available": False, "late_share": None, "late_orders": None, "eligible_orders": 0, "by_region": {}}
    eligible = orders.loc[orders["is_late"].notna()]
    late_orders = int(eligible["is_late"].sum())
    by_region = {}
    for level in REGION_COLUMNS:
        if level in eligible.columns:
            table = eligible.groupby(level, as_index=False).agg(orders=("order_id", "nunique"), late_orders=("is_late", "sum"))
            table["late_share"] = table["late_orders"].div(table["orders"].where(table["orders"].ne(0))).fillna(0.0)
            by_region[level] = table.sort_values("late_share", ascending=False, kind="stable").reset_index(drop=True)
    return {"available": True, "late_share": late_orders / len(eligible) if len(eligible) else 0.0,
            "late_orders": late_orders, "eligible_orders": len(eligible), "by_region": by_region}


def delivery_review_metrics(data: pd.DataFrame) -> Dict[str, object]:
    """Return mean review by delivery bucket and Pearson correlation when available."""
    orders = _orders(data)
    if "review_score" not in orders.columns:
        return {"available": False, "by_bucket": pd.DataFrame(columns=["delivery_bucket", "average_rating", "orders"]), "correlation": None, "sample_orders": 0}
    eligible = orders.dropna(subset=["delivery_days", "review_score"]).copy()
    bucket = pd.cut(eligible["delivery_days"], bins=DELIVERY_BUCKETS, labels=DELIVERY_LABELS, include_lowest=True, right=True)
    eligible["delivery_bucket"] = bucket
    by_bucket = eligible.groupby("delivery_bucket", observed=False, as_index=False).agg(average_rating=("review_score", "mean"), orders=("order_id", "nunique"))
    corr = eligible["delivery_days"].corr(eligible["review_score"]) if len(eligible) >= 2 and eligible["delivery_days"].nunique() > 1 and eligible["review_score"].nunique() > 1 else None
    return {"available": True, "by_bucket": by_bucket, "correlation": float(corr) if pd.notna(corr) else None, "sample_orders": len(eligible)}


def delivery_distribution_chart(distribution: pd.DataFrame) -> go.Figure:
    """Create a bar chart of order counts by delivery duration bucket."""
    fig = go.Figure(go.Bar(x=distribution["delivery_bucket"], y=distribution["orders"], customdata=distribution["share"],
                           marker_color="#2563eb", hovertemplate="%{x}<br>Orders: %{y}<br>Share: %{customdata:.1%}<extra></extra>"))
    fig.update_layout(title="Delivery time distribution", xaxis_title="Delivery time", yaxis_title="Orders")
    return fig


def average_delivery_chart(summary: pd.DataFrame, level: str) -> go.Figure:
    """Create a bar chart for mean delivery days by region or category."""
    label = "category" if level == "category" else level
    fig = px.bar(summary, x=label, y="average_delivery_days", hover_data=["orders"], title=f"Average delivery time by {level}", color_discrete_sequence=["#0f766e"])
    fig.update_layout(xaxis_title=level.title(), yaxis_title="Average delivery days")
    return fig


def rating_by_delivery_chart(summary: pd.DataFrame) -> go.Figure:
    """Create a rating-by-delivery-duration chart."""
    fig = go.Figure(go.Bar(x=summary["delivery_bucket"].astype(str), y=summary["average_rating"], customdata=summary["orders"],
                           marker_color="#f97316", hovertemplate="%{x}<br>Average rating: %{y:.2f}<br>Orders: %{customdata}<extra></extra>"))
    fig.update_layout(title="Average review rating by delivery time", xaxis_title="Delivery time", yaxis_title="Average review score")
    return fig


def delivery_insights(data: pd.DataFrame, distribution: pd.DataFrame, late: Dict[str, object], review: Dict[str, object]) -> List[str]:
    """Generate three findings, explicitly noting correlation is not causation."""
    orders = _orders(data)
    measured = orders["delivery_days"].dropna()
    if measured.empty:
        raise ValueError("No completed orders with valid delivery duration are available for insights.")
    mean_days = float(measured.mean())
    median_days = float(measured.median())
    fastest = distribution.sort_values(["orders", "delivery_bucket"], ascending=[False, True], kind="stable").iloc[0]
    findings = [f"Average delivery took {mean_days:.1f} days and the median was {median_days:.1f} days across {len(measured):,} completed orders; {fastest['delivery_bucket']} was the most common bucket ({int(fastest['orders']):,} orders)."]
    if late["available"]:
        findings.append(f"{late['late_share']:.1%} of orders with an estimated delivery date arrived after that estimate ({late['late_orders']:,} of {late['eligible_orders']:,}).")
    else:
        findings.append("Late-delivery share could not be calculated because no estimated delivery date field is available.")
    if review["available"] and review["correlation"] is not None:
        relation = "negative" if review["correlation"] < 0 else "positive" if review["correlation"] > 0 else "no linear"
        findings.append(f"Delivery time and review score have a {relation} correlation (Pearson r={review['correlation']:.2f}, n={review['sample_orders']:,}); correlation is not causation, and other factors may explain this association.")
    elif review["available"]:
        findings.append(f"Average ratings by delivery-time bucket are shown for {review['sample_orders']:,} orders, but correlation is undefined with the available variation; correlation would not establish causation.")
    else:
        findings.append("Review-score analysis is unavailable because no review score field is present; any observed correlation in delivery data would not establish causation.")
    return findings


def analyze_delivery(data: pd.DataFrame) -> Dict[str, object]:
    """Build delivery distribution, breakdowns, lateness, review analysis, and insights."""
    distribution = delivery_distribution(data)
    late = late_delivery_metrics(data)
    review = delivery_review_metrics(data)
    by_region = {level: average_delivery_by(data, level) for level in REGION_COLUMNS if level in _orders(data).columns}
    by_category = average_delivery_by(data, "category") if "category" in _orders(data).columns else pd.DataFrame()
    charts = {"distribution": delivery_distribution_chart(distribution)}
    charts.update({f"{level}_delivery": average_delivery_chart(table, level) for level, table in by_region.items()})
    if not by_category.empty:
        charts["category_delivery"] = average_delivery_chart(by_category, "category")
    if review["available"]:
        charts["rating_by_delivery"] = rating_by_delivery_chart(review["by_bucket"])
    return {"distribution": distribution, "by_region": by_region, "by_category": by_category,
            "late": late, "review": review, "charts": charts,
            "insights": delivery_insights(data, distribution, late, review)}
