"""Customer acquisition, repeat purchasing, monthly metrics, and insights."""

from typing import Dict, List

import pandas as pd
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}


def _valid_sales(data: pd.DataFrame) -> pd.DataFrame:
    required = {"order_id", "customer_id", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required customer columns: {sorted(missing)}")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    date_col = next((c for c in ("order_date", "date", "order_timestamp") if c in data.columns), None)
    if date_col is None:
        raise ValueError("Customer analysis requires an order_date column.")
    frame = data.loc[mask].copy()
    frame["_date"] = pd.to_datetime(frame[date_col], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    frame = frame.loc[frame["_date"].notna()]
    if frame["revenue"].isna().any():
        raise ValueError("Valid dated sales rows contain missing or non-numeric revenue.")
    frame = frame.loc[frame["customer_id"].notna() & frame["order_id"].notna()].copy()
    return frame


def _order_table(data: pd.DataFrame, freq: str = "M") -> pd.DataFrame:
    """Collapse line items into customer orders and assign reporting periods."""
    if freq not in {"M", "MS", "Q", "QS", "Y", "YS", "W", "D"}:
        raise ValueError("freq must be a supported pandas period frequency (for example 'M').")
    frame = _valid_sales(data)
    # An order must belong to one customer and date. Fail rather than silently
    # multiply a single order across customers or periods.
    conflicts = frame.groupby("order_id").agg(customers=("customer_id", "nunique"), dates=("_date", "nunique"))
    if (conflicts["customers"] > 1).any() or (conflicts["dates"] > 1).any():
        raise ValueError("Each order_id must map to exactly one customer and order date.")
    orders = frame.groupby("order_id", as_index=False, sort=False).agg(
        customer_id=("customer_id", "first"), order_date=("_date", "min"), revenue=("revenue", "sum")
    )
    orders["period"] = orders["order_date"].dt.to_period(freq)
    first_period = orders.groupby("customer_id")["period"].min()
    orders["first_order_period"] = orders["customer_id"].map(first_period)
    orders["customer_type"] = orders["period"].eq(orders["first_order_period"]).map({True: "new", False: "repeat"})
    return orders


def classify_customers_by_period(data: pd.DataFrame, freq: str = "M") -> pd.DataFrame:
    """Classify customers as new/repeat for each period they place a valid order.

    A customer is new in their first valid-order period and repeat in every
    subsequent period with an order. Multiple orders in a period count once.
    """
    orders = _order_table(data, freq=freq)
    return (orders.groupby(["period", "customer_id"], as_index=False, sort=True)
            .agg(customer_type=("customer_type", "first"), orders=("order_id", "nunique"), revenue=("revenue", "sum")))


def monthly_customer_metrics(data: pd.DataFrame) -> pd.DataFrame:
    """Return monthly new/repeat customers, revenue mix, and purchase metrics.

    Repeat purchase rate is repeat active customers divided by all active
    customers in the month. Average orders per customer is monthly orders
    divided by monthly active customers.
    """
    orders = _order_table(data, freq="M")
    if orders.empty:
        return pd.DataFrame(columns=["new_customers", "repeat_customers", "new_revenue", "repeat_revenue", "new_revenue_share", "repeat_revenue_share", "customers", "orders", "repeat_purchase_rate", "average_orders_per_customer"])
    customers = (orders.groupby(["period", "customer_id"], as_index=False)
                 .agg(customer_type=("customer_type", "first"), revenue=("revenue", "sum")))
    counts = customers.pivot_table(index="period", columns="customer_type", values="customer_id", aggfunc="nunique", fill_value=0)
    revenue = customers.pivot_table(index="period", columns="customer_type", values="revenue", aggfunc="sum", fill_value=0)
    date_col = next((c for c in ("order_date", "date", "order_timestamp") if c in data.columns), None)
    all_periods = pd.to_datetime(data[date_col], errors="coerce").dropna().dt.to_period("M") if date_col else orders["period"]
    start_period = min(orders["period"].min(), all_periods.min()) if len(all_periods) else orders["period"].min()
    end_period = max(orders["period"].max(), all_periods.max()) if len(all_periods) else orders["period"].max()
    result = pd.DataFrame(index=pd.period_range(start_period, end_period, freq="M", name="period"))
    for kind in ("new", "repeat"):
        result[f"{kind}_customers"] = counts[kind].reindex(result.index, fill_value=0) if kind in counts else 0
        result[f"{kind}_revenue"] = revenue[kind].reindex(result.index, fill_value=0) if kind in revenue else 0.0
    result["customers"] = result["new_customers"] + result["repeat_customers"]
    result["orders"] = orders.groupby("period")["order_id"].nunique().reindex(result.index, fill_value=0)
    total_revenue = result["new_revenue"] + result["repeat_revenue"]
    result["new_revenue_share"] = result["new_revenue"].div(total_revenue.where(total_revenue.ne(0))).fillna(0.0)
    result["repeat_revenue_share"] = result["repeat_revenue"].div(total_revenue.where(total_revenue.ne(0))).fillna(0.0)
    result["repeat_purchase_rate"] = result["repeat_customers"].div(result["customers"].where(result["customers"].ne(0))).fillna(0.0)
    result["average_orders_per_customer"] = result["orders"].div(result["customers"].where(result["customers"].ne(0))).fillna(0.0)
    return result


def repeat_purchase_metrics(data: pd.DataFrame) -> Dict[str, float | int]:
    """Return overall repeat purchase rate and average orders per customer."""
    orders = _order_table(data, freq="M")
    if orders.empty:
        return {"customers": 0, "repeat_customers": 0, "orders": 0, "repeat_purchase_rate": 0.0, "average_orders_per_customer": 0.0}
    order_counts = orders.groupby("customer_id")["order_id"].nunique()
    customers, total_orders = len(order_counts), int(order_counts.sum())
    repeats = int(order_counts.gt(1).sum())
    return {
        "customers": customers,
        "repeat_customers": repeats,
        "orders": total_orders,
        "repeat_purchase_rate": repeats / customers if customers else 0.0,
        "average_orders_per_customer": total_orders / customers if customers else 0.0,
    }


def monthly_customer_chart(metrics: pd.DataFrame) -> go.Figure:
    """Create stacked monthly bars for new and repeat active customer counts."""
    x = metrics.index.astype(str)
    fig = go.Figure()
    fig.add_bar(x=x, y=metrics["new_customers"], name="New customers", marker_color="#2563eb")
    fig.add_bar(x=x, y=metrics["repeat_customers"], name="Repeat customers", marker_color="#0f766e")
    fig.update_layout(title="Monthly new vs repeat customers", xaxis_title="Month", yaxis_title="Customers", barmode="stack", hovermode="x unified")
    return fig


def customer_insights(metrics: pd.DataFrame, overall: Dict[str, float | int]) -> List[str]:
    """Generate three plain-English customer findings."""
    if metrics.empty:
        raise ValueError("No valid dated customer orders are available for insights.")
    total_new = int(metrics["new_customers"].sum())
    total_repeat = int(metrics["repeat_customers"].sum())
    acquisition_month = metrics["new_customers"].idxmax()
    revenue_total = metrics["new_revenue"].sum() + metrics["repeat_revenue"].sum()
    repeat_share = metrics["repeat_revenue"].sum() / revenue_total if revenue_total else 0.0
    best_repeat_month = metrics["repeat_purchase_rate"].idxmax()
    return [
        f"{total_new:,} new-customer monthly activations and {total_repeat:,} repeat-customer monthly activations were recorded; customers can appear in both groups across different months.",
        f"Repeat customers generated {repeat_share:.1%} of revenue across the reporting period.",
        f"The highest monthly repeat purchase rate was {metrics.loc[best_repeat_month, 'repeat_purchase_rate']:.1%} in {best_repeat_month}; overall, {overall['repeat_purchase_rate']:.1%} of customers placed more than one order, averaging {overall['average_orders_per_customer']:.2f} orders each.",
    ]


def build_customer_analysis(data: pd.DataFrame) -> Dict[str, object]:
    """Build monthly customer metrics, stacked chart, overall rates, and insights."""
    metrics = monthly_customer_metrics(data)
    overall = repeat_purchase_metrics(data)
    return {"monthly_metrics": metrics, "overall_metrics": overall, "chart": monthly_customer_chart(metrics), "insights": customer_insights(metrics, overall)}
