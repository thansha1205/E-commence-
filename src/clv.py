"""Historical, formula-based, and optional predictive customer lifetime value."""

from typing import Dict, Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from src.rfm import calculate_rfm


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}


def _orders(data: pd.DataFrame) -> pd.DataFrame:
    required = {"order_id", "customer_id", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required CLV fields: {sorted(missing)}")
    date_col = next((c for c in ("order_date", "date", "order_timestamp") if c in data.columns), None)
    if date_col is None:
        raise ValueError("CLV requires an order date column.")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask & data["customer_id"].notna() & data["order_id"].notna()].copy()
    frame["_date"] = pd.to_datetime(frame[date_col], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    frame = frame.loc[frame["_date"].notna() & frame["revenue"].notna()]
    orders = frame.groupby(["customer_id", "order_id"], as_index=False).agg(order_date=("_date", "min"), revenue=("revenue", "sum"))
    return orders


def customer_clv(data: pd.DataFrame) -> pd.DataFrame:
    """Return per-customer historical and formula-based CLV with RFM segments.

    Formula assumptions: annual purchase frequency is distinct orders divided
    by the full observed data-window length (minimum window 1 year); expected
    lifespan is the mean observed first-to-last purchase span, floored at 1
    year because single-purchase customers are right-censored. Formula CLV is
    AOV × annual purchase frequency × assumed lifespan. It excludes margin,
    discounting, and future acquisition/churn changes.
    """
    orders = _orders(data)
    if orders.empty:
        return pd.DataFrame(columns=["customer_id", "historical_clv", "aov", "purchase_frequency_annual", "lifespan_years_assumed", "formula_clv", "segment"])
    window_years = max((orders["order_date"].max() - orders["order_date"].min()).days / 365.25, 1.0)
    customers = orders.groupby("customer_id", as_index=False).agg(
        historical_clv=("revenue", "sum"), orders=("order_id", "nunique"),
        first_order_date=("order_date", "min"), last_order_date=("order_date", "max"),
    )
    customers["aov"] = customers["historical_clv"].div(customers["orders"])
    customers["purchase_frequency_annual"] = customers["orders"].div(window_years)
    observed_lifespans = (customers["last_order_date"] - customers["first_order_date"]).dt.days / 365.25
    assumed_lifespan = max(float(observed_lifespans.mean()), 1.0)
    customers["lifespan_years_assumed"] = assumed_lifespan
    customers["formula_clv"] = customers["aov"] * customers["purchase_frequency_annual"] * assumed_lifespan
    rfm = calculate_rfm(data)[["customer_id", "segment", "recency", "frequency", "monetary", "rfm_score"]]
    return customers.merge(rfm, on="customer_id", how="left").sort_values("historical_clv", ascending=False, kind="stable").reset_index(drop=True)


def clv_by_segment(clv: pd.DataFrame) -> pd.DataFrame:
    """Summarize historical/formula CLV and revenue share by RFM segment."""
    if clv.empty:
        return pd.DataFrame(columns=["segment", "customers", "historical_revenue", "revenue_share", "average_historical_clv", "average_formula_clv"])
    summary = clv.groupby("segment", as_index=False).agg(
        customers=("customer_id", "nunique"), historical_revenue=("historical_clv", "sum"),
        average_historical_clv=("historical_clv", "mean"), average_formula_clv=("formula_clv", "mean"),
    )
    total = summary["historical_revenue"].sum()
    summary["revenue_share"] = summary["historical_revenue"].div(total).fillna(0.0) if total else 0.0
    return summary.sort_values("historical_revenue", ascending=False, kind="stable").reset_index(drop=True)


def clv_by_cohort(data: pd.DataFrame, clv: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    """Summarize customer counts and CLV by first-purchase month cohort."""
    orders = _orders(data)
    if orders.empty:
        return pd.DataFrame(columns=["cohort_month", "customers", "historical_revenue", "average_historical_clv"])
    first = orders.groupby("customer_id", as_index=False).agg(first_order_date=("order_date", "min"))
    first["cohort_month"] = first["first_order_date"].dt.to_period("M")
    values = clv if clv is not None else customer_clv(data)
    cohort = first.merge(values[["customer_id", "historical_clv"]], on="customer_id", how="left")
    return cohort.groupby("cohort_month", as_index=False).agg(customers=("customer_id", "nunique"), historical_revenue=("historical_clv", "sum"), average_historical_clv=("historical_clv", "mean")).sort_values("cohort_month").reset_index(drop=True)


def cohort_retention(data: pd.DataFrame) -> pd.DataFrame:
    """Return a cohort-by-month retention matrix, with month 0 as acquisition."""
    orders = _orders(data)
    if orders.empty:
        return pd.DataFrame()
    orders["order_month"] = orders["order_date"].dt.to_period("M")
    first_month = orders.groupby("customer_id")["order_month"].transform("min")
    orders["cohort_month"] = first_month
    orders["cohort_age"] = (orders["order_month"].dt.year - first_month.dt.year) * 12 + orders["order_month"].dt.month - first_month.dt.month
    active = orders.groupby(["cohort_month", "cohort_age"])["customer_id"].nunique().unstack(fill_value=0)
    cohort_sizes = active[0].replace(0, np.nan)
    retention = active.div(cohort_sizes, axis=0)
    retention.index = retention.index.astype(str)
    retention.columns = [f"Month {int(age)}" for age in retention.columns]
    return retention


def retention_heatmap(retention: pd.DataFrame) -> go.Figure:
    """Plot cohort retention percentages as a heatmap."""
    fig = go.Figure(go.Heatmap(z=retention.to_numpy() * 100, x=list(retention.columns), y=list(retention.index), colorscale="Blues", zmin=0, zmax=100, colorbar={"title": "Retained %"}, hovertemplate="Cohort: %{y}<br>%{x}: %{z:.1f}%<extra></extra>"))
    fig.update_layout(title="Customer cohort retention", xaxis_title="Months since first purchase", yaxis_title="Acquisition month")
    return fig


def predictive_clv(data: pd.DataFrame, months: int = 6) -> Dict[str, object]:
    """Optionally fit BG/NBD and Gamma-Gamma for expected CLV over 6–12 months."""
    if not 6 <= months <= 12:
        raise ValueError("Predictive CLV horizon must be between 6 and 12 months.")
    try:
        from lifetimes import BetaGeoFitter, GammaGammaFitter
        from lifetimes.utils import summary_data_from_transaction_data
    except ImportError:
        return {"available": False, "reason": "The optional `lifetimes` library is not installed."}
    orders = _orders(data)
    if orders["revenue"].le(0).any():
        orders = orders.loc[orders["revenue"].gt(0)]
    if orders["customer_id"].nunique() < 2:
        return {"available": False, "reason": "At least two customers with positive revenue are required to fit predictive CLV."}
    try:
        summary = summary_data_from_transaction_data(orders, customer_id_col="customer_id", datetime_col="order_date", monetary_value_col="revenue", observation_period_end=orders["order_date"].max(), freq="D")
        summary = summary.replace([np.inf, -np.inf], np.nan).dropna()
        eligible = summary.loc[(summary["frequency"] > 0) & (summary["monetary_value"] > 0)]
        if len(eligible) < 2:
            return {"available": False, "reason": "Too few repeat purchasers with positive spend for Gamma-Gamma estimation."}
        bg = BetaGeoFitter(penalizer_coef=0.01)
        bg.fit(summary["frequency"], summary["recency"], summary["T"])
        gg = GammaGammaFitter(penalizer_coef=0.01)
        gg.fit(eligible["frequency"], eligible["monetary_value"])
        expected = gg.customer_lifetime_value(bg, summary["frequency"], summary["recency"], summary["T"], summary["monetary_value"], time=months, freq="D", discount_rate=0.01)
        result = expected.rename("predictive_clv").reset_index().rename(columns={expected.index.name or "index": "customer_id"})
        return {"available": True, "months": months, "customers": result, "note": "BG/NBD estimates future purchase frequency and Gamma-Gamma estimates spend per purchase; these are model-based projections, not guarantees."}
    except Exception as exc:
        return {"available": False, "reason": f"Predictive model could not be fit: {str(exc)[:250]}"}


def clv_charts(summary: pd.DataFrame, top_customers: pd.DataFrame, retention: pd.DataFrame) -> Dict[str, go.Figure]:
    """Create CLV by segment, top-customer, and retention visuals."""
    segment_fig = go.Figure(go.Bar(x=summary["segment"], y=summary["average_historical_clv"], name="Avg historical CLV", marker_color="#2563eb"))
    segment_fig.update_layout(title="Average historical CLV by RFM segment", xaxis_title="RFM segment", yaxis_title="Average CLV")
    top_fig = go.Figure(go.Bar(x=top_customers["customer_id"].astype(str), y=top_customers["historical_clv"], marker_color="#0f766e"))
    top_fig.update_layout(title="Top 20 customers by historical CLV", xaxis_title="Customer", yaxis_title="Historical CLV")
    return {"segment_clv": segment_fig, "top_customers": top_fig, "retention": retention_heatmap(retention)}


def analyze_clv(data: pd.DataFrame, predictive_months: int = 6) -> Dict[str, object]:
    """Build CLV summaries, top customers, cohort retention, and optional model."""
    clv = customer_clv(data)
    segments = clv_by_segment(clv)
    cohorts = clv_by_cohort(data, clv)
    retention = cohort_retention(data)
    top = clv.nlargest(20, "historical_clv").reset_index(drop=True)
    predictive = predictive_clv(data, months=predictive_months)
    if predictive["available"]:
        clv = clv.merge(predictive["customers"], on="customer_id", how="left")
        top = clv.nlargest(20, "historical_clv").reset_index(drop=True)
    charts = clv_charts(segments, top, retention)
    return {"customers": clv, "segments": segments, "cohorts": cohorts, "top_customers": top,
            "retention": retention, "predictive": predictive, "charts": charts,
            "formula_assumptions": "Annual purchase frequency = orders / observed data-window years (minimum 1 year). Lifespan = mean observed first-to-last purchase span, floored at 1 year for right-censored single-purchase customers. Formula CLV = AOV × annual frequency × assumed lifespan; it excludes margin, discounting, acquisition costs, and changes in future behavior."}
