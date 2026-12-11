"""Payment method performance, installment usage, trends, charts, and insights."""

from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
METHOD_COLUMNS = ("payment_method", "payment_type", "payment", "paymentmode", "payment_mode", "paymentmethod")
INSTALLMENT_COLUMNS = ("installments", "installment_count", "payment_installments", "installments_count", "number_of_installments", "payment_installments_count")
DATE_COLUMNS = ("order_date", "date", "order_timestamp")


def _valid_sales(data: pd.DataFrame) -> pd.DataFrame:
    missing = {"order_id", "revenue"}.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required payment columns: {sorted(missing)}")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask].copy()
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    if frame["order_id"].isna().any() or frame["revenue"].isna().any():
        raise ValueError("Valid sales rows must have order IDs and numeric revenue.")
    return frame


def payment_method_column(data: pd.DataFrame) -> Optional[str]:
    """Return the recognized payment method field, if available."""
    return next((column for column in METHOD_COLUMNS if column in data.columns), None)


def payment_metrics(data: pd.DataFrame) -> pd.DataFrame:
    """Summarize valid revenue, unique orders, AOV, and shares by payment method."""
    frame = _valid_sales(data)
    method_col = payment_method_column(frame)
    if method_col is None:
        raise ValueError(f"Payment analysis requires one of {METHOD_COLUMNS}.")
    method = frame[method_col].astype("string").str.strip()
    frame["_payment_method"] = method.mask(method.isna() | method.eq(""), "Unknown / missing")
    summary = frame.groupby("_payment_method", as_index=False, sort=False).agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"))
    summary["aov"] = summary["revenue"].div(summary["orders"].where(summary["orders"].ne(0)))
    revenue_total = float(summary["revenue"].sum())
    order_total = int(frame["order_id"].nunique())
    summary["revenue_share"] = summary["revenue"].div(revenue_total).fillna(0.0) if revenue_total else 0.0
    summary["order_share"] = summary["orders"].div(order_total).fillna(0.0) if order_total else 0.0

    installment_col = next((column for column in INSTALLMENT_COLUMNS if column in frame.columns), None)
    if installment_col:
        values = frame[installment_col]
        frame["_installment_value"] = values.map({True: 2, False: 1}).astype("Float64") if pd.api.types.is_bool_dtype(values) else pd.to_numeric(values, errors="coerce")
        # Collapse duplicate line rows to one installment flag per order/method.
        order_installments = frame.groupby(["order_id", "_payment_method"], as_index=False).agg(installments=("_installment_value", "max"))
        order_installments["_uses_installments"] = order_installments["installments"].gt(1)
        usage = order_installments.groupby("_payment_method").agg(installment_orders=("_uses_installments", "sum"), installment_orders_observed=("installments", "count"))
        summary = summary.merge(usage, left_on="_payment_method", right_index=True, how="left")
        summary["installment_orders"] = summary["installment_orders"].fillna(0).astype(int)
        summary["installment_usage_rate"] = summary["installment_orders"].div(summary["installment_orders_observed"].where(summary["installment_orders_observed"].ne(0))).fillna(0.0)
    else:
        summary["installment_orders"] = pd.NA
        summary["installment_orders_observed"] = pd.NA
        summary["installment_usage_rate"] = pd.NA
    return summary.rename(columns={"_payment_method": "payment_method"}).sort_values(["revenue", "payment_method"], ascending=[False, True], kind="stable").reset_index(drop=True)


def payment_trend(data: pd.DataFrame, freq: str = "M") -> pd.DataFrame:
    """Return revenue by period and payment method (monthly by default)."""
    if freq not in {"M", "Q", "Y"}:
        raise ValueError("freq must be 'M', 'Q', or 'Y'.")
    frame = _valid_sales(data)
    method_col = payment_method_column(frame)
    date_col = next((column for column in DATE_COLUMNS if column in frame.columns), None)
    if method_col is None:
        raise ValueError(f"Payment analysis requires one of {METHOD_COLUMNS}.")
    if date_col is None:
        raise ValueError(f"Payment trend requires one of {DATE_COLUMNS}.")
    frame["_date"] = pd.to_datetime(frame[date_col], errors="coerce")
    frame = frame.loc[frame["_date"].notna()].copy()
    method = frame[method_col].astype("string").str.strip()
    frame["payment_method"] = method.mask(method.isna() | method.eq(""), "Unknown / missing")
    frame["period"] = frame["_date"].dt.to_period(freq)
    return frame.groupby(["period", "payment_method"], as_index=False, observed=True).agg(
        revenue=("revenue", "sum"), orders=("order_id", "nunique")
    ).sort_values(["period", "payment_method"], kind="stable").reset_index(drop=True)


def payment_revenue_chart(summary: pd.DataFrame) -> go.Figure:
    """Create horizontal revenue bars by payment method."""
    ordered = summary.sort_values("revenue", ascending=True)
    fig = go.Figure(go.Bar(
        x=ordered["revenue"], y=ordered["payment_method"], orientation="h",
        customdata=ordered[["orders", "aov", "revenue_share"]], marker_color="#2563eb", name="Revenue",
        hovertemplate="%{y}<br>Revenue: %{x:,.2f}<br>Orders: %{customdata[0]}<br>AOV: %{customdata[1]:,.2f}<br>Revenue share: %{customdata[2]:.1%}<extra></extra>",
    ))
    fig.update_layout(title="Revenue by payment method", xaxis_title="Revenue", yaxis_title="Payment method", yaxis={"categoryorder": "total ascending"})
    return fig


def payment_trend_chart(trend: pd.DataFrame) -> go.Figure:
    """Create stacked monthly revenue bars by payment method."""
    fig = go.Figure()
    for method, rows in trend.groupby("payment_method", sort=False):
        fig.add_bar(x=rows["period"].astype(str), y=rows["revenue"], name=str(method),
                    customdata=rows["orders"], hovertemplate="%{x}<br>%{fullData.name}<br>Revenue: %{y:,.2f}<br>Orders: %{customdata}<extra></extra>")
    fig.update_layout(title="Payment method revenue over time", xaxis_title="Month", yaxis_title="Revenue", barmode="stack", hovermode="x unified")
    return fig


def payment_insights(summary: pd.DataFrame, trend: pd.DataFrame) -> List[str]:
    """Generate three data-backed insights about payment method performance."""
    if summary.empty:
        raise ValueError("No valid payment records are available for insights.")
    leader = summary.iloc[0]
    findings = [f"{leader['payment_method']} leads payment methods with {leader['revenue']:,.2f} revenue ({leader['revenue_share']:.1%} share) across {int(leader['orders']):,} orders."]
    aov_rank = summary.sort_values(["aov", "payment_method"], ascending=[False, True], kind="stable")
    findings.append(f"{aov_rank.iloc[0]['payment_method']} has the highest AOV ({aov_rank.iloc[0]['aov']:,.2f}); {aov_rank.iloc[-1]['payment_method']} has the lowest ({aov_rank.iloc[-1]['aov']:,.2f}).")
    trend_sentence = ""
    if not trend.empty:
        period_revenue = trend.groupby("period")["revenue"].sum()
        peak_period = period_revenue.idxmax()
        trend_sentence = f" {peak_period} was the highest revenue month at {period_revenue.loc[peak_period]:,.2f}."
    if summary["installment_usage_rate"].notna().any():
        eligible = summary.loc[summary["installment_usage_rate"].notna()].sort_values("installment_usage_rate", ascending=False)
        all_orders = int(summary["installment_orders_observed"].sum())
        installment_orders = int(summary["installment_orders"].fillna(0).sum())
        installment_text = f"Installments were used on {installment_orders:,} of {all_orders:,} orders with observed installment data ({installment_orders / all_orders:.1%}); highest usage was with {eligible.iloc[0]['payment_method']} ({eligible.iloc[0]['installment_usage_rate']:.1%})." if all_orders else "No installment orders were recorded."
        findings.append(installment_text + trend_sentence)
    else:
        findings.append("Installment usage could not be measured because the dataset has no installment-count field." + trend_sentence)
    return findings


def analyze_payments(data: pd.DataFrame) -> Dict[str, object]:
    """Build payment summaries, monthly trend, charts, and three insights."""
    summary = payment_metrics(data)
    trend = payment_trend(data, freq="M")
    return {"summary": summary, "trend": trend, "revenue_chart": payment_revenue_chart(summary),
            "trend_chart": payment_trend_chart(trend), "insights": payment_insights(summary, trend)}
