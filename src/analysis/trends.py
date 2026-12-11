"""Monthly and yearly sales trends, growth measures, and Plotly charts."""

from typing import Dict
import warnings

import pandas as pd
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
METRICS = ("revenue", "orders", "aov")


def _valid_order_rows(data: pd.DataFrame) -> pd.DataFrame:
    """Select valid orders using the cleaning flag or the business status rule."""
    if "is_valid_order" in data.columns:
        values = data["is_valid_order"]
        if pd.api.types.is_bool_dtype(values):
            mask = values.fillna(False)
        else:
            mask = values.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
        return data.loc[mask].copy()
    if "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        return data.loc[status.notna() & ~status.isin(INVALID_ORDER_STATUSES)].copy()
    raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")


def _prepare(data: pd.DataFrame) -> pd.DataFrame:
    required = {"order_date", "order_id", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required trend columns: {sorted(missing)}")
    frame = _valid_order_rows(data)
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    # Rows with unparseable/missing order dates cannot be assigned to a time period.
    undated = int(frame["order_date"].isna().sum())
    if undated:
        warnings.warn(
            f"Excluding {undated} valid row(s) with missing or unparseable order_date from trend calculations.",
            UserWarning,
            stacklevel=2,
        )
    return frame.loc[frame["order_date"].notna()]


def _summarize(grouped: pd.core.groupby.generic.DataFrameGroupBy, period_name: str) -> pd.DataFrame:
    summary = grouped.agg(
        revenue=("revenue", lambda values: values.sum(min_count=1)),
        orders=("order_id", "nunique"),
    )
    summary["aov"] = summary["revenue"] / summary["orders"].where(summary["orders"].ne(0))
    summary.loc[summary["orders"].eq(0), "aov"] = 0.0
    summary.index.name = period_name
    return summary


def _growth(current: pd.Series, previous: pd.Series) -> pd.Series:
    """Calculate percent growth, leaving zero/missing comparison bases undefined."""
    return ((current / previous) - 1).where(previous.notna() & previous.ne(0)).replace([float("inf"), -float("inf")], pd.NA)


def _add_monthly_growth(monthly: pd.DataFrame) -> pd.DataFrame:
    for metric in METRICS:
        mom = _growth(monthly[metric], monthly[metric].shift(1))
        mom.loc[monthly["is_incomplete_month"] | monthly["is_incomplete_month"].shift(1, fill_value=True)] = pd.NA
        yoy = _growth(monthly[metric], monthly[metric].shift(12))
        yoy.loc[monthly["is_incomplete_month"] | monthly["is_incomplete_month"].shift(12, fill_value=True)] = pd.NA
        monthly[f"{metric}_mom_growth"] = mom
        monthly[f"{metric}_yoy_growth"] = yoy
    return monthly


def monthly_metrics(data: pd.DataFrame) -> pd.DataFrame:
    """Return monthly revenue, unique orders, AOV, growth, and completeness flags.

    Months with no observed orders between the dataset's endpoints are included
    with zero revenue/orders. The first and last month are flagged as incomplete
    if observed dates do not cover that month's first and last calendar day.
    Growth rates involving a flagged month are suppressed to avoid comparing
    partial periods as if they were complete.
    """
    frame = _prepare(data)
    if frame.empty:
        empty = pd.DataFrame(index=pd.PeriodIndex([], freq="M", name="month"))
        for metric in METRICS:
            empty[metric] = pd.Series(dtype="float64")
            empty[f"{metric}_mom_growth"] = pd.Series(dtype="float64")
            empty[f"{metric}_yoy_growth"] = pd.Series(dtype="float64")
        for flag in ("is_first_month", "is_last_month", "is_incomplete_month"):
            empty[flag] = pd.Series(dtype="bool")
        empty["incomplete_reason"] = pd.Series(dtype="string")
        return empty

    frame["month"] = frame["order_date"].dt.to_period("M")
    grouped = frame.groupby("month", observed=True)
    summary = _summarize(grouped, "month")
    all_months = pd.period_range(summary.index.min(), summary.index.max(), freq="M", name="month")
    summary = summary.reindex(all_months, fill_value=0)
    first_month, last_month = all_months[0], all_months[-1]
    first_day = frame["order_date"].min().normalize()
    last_day = frame["order_date"].max().normalize()
    first_incomplete = first_day > first_month.start_time.normalize()
    last_incomplete = last_day < last_month.end_time.normalize()
    summary["is_first_month"] = summary.index == first_month
    summary["is_last_month"] = summary.index == last_month
    summary["is_incomplete_month"] = (
        (summary["is_first_month"] & first_incomplete)
        | (summary["is_last_month"] & last_incomplete)
    )
    summary["incomplete_reason"] = ""
    if first_incomplete:
        summary.loc[first_month, "incomplete_reason"] = "partial first month"
    if last_incomplete:
        reason = summary.loc[last_month, "incomplete_reason"]
        summary.loc[last_month, "incomplete_reason"] = f"{reason}; partial last month" if reason else "partial last month"
    return _add_monthly_growth(summary)


def yearly_metrics(data: pd.DataFrame) -> pd.DataFrame:
    """Return annual revenue, unique orders, AOV, growth, and coverage flags."""
    frame = _prepare(data)
    if frame.empty:
        empty = pd.DataFrame(index=pd.Index([], dtype="int64", name="year"))
        for metric in METRICS:
            empty[metric] = pd.Series(dtype="float64")
            empty[f"{metric}_yoy_growth"] = pd.Series(dtype="float64")
        for flag in ("is_first_year", "is_last_year", "is_incomplete_year"):
            empty[flag] = pd.Series(dtype="bool")
        return empty
    frame["year"] = frame["order_date"].dt.year
    summary = _summarize(frame.groupby("year", observed=True), "year")
    years = range(int(summary.index.min()), int(summary.index.max()) + 1)
    summary = summary.reindex(pd.Index(years, name="year"), fill_value=0)
    first_year, last_year = summary.index[0], summary.index[-1]
    first_year_incomplete = frame["order_date"].min().normalize() > pd.Timestamp(first_year, 1, 1)
    last_year_incomplete = frame["order_date"].max().normalize() < pd.Timestamp(last_year, 12, 31)
    summary["is_first_year"] = summary.index == first_year
    summary["is_last_year"] = summary.index == last_year
    summary["is_incomplete_year"] = (
        (summary["is_first_year"] & first_year_incomplete)
        | (summary["is_last_year"] & last_year_incomplete)
    )
    for metric in METRICS:
        growth = _growth(summary[metric], summary[metric].shift(1))
        growth.loc[summary["is_incomplete_year"] | summary["is_incomplete_year"].shift(1, fill_value=True)] = pd.NA
        summary[f"{metric}_yoy_growth"] = growth
    return summary


def monthly_revenue(data: pd.DataFrame) -> pd.Series:
    """Return valid-order revenue indexed by month, with partial-month flags."""
    return monthly_metrics(data)["revenue"]


def monthly_orders(data: pd.DataFrame) -> pd.Series:
    """Return unique valid orders indexed by month."""
    return monthly_metrics(data)["orders"]


def monthly_aov(data: pd.DataFrame) -> pd.Series:
    """Return valid-order AOV indexed by month."""
    return monthly_metrics(data)["aov"]


def monthly_growth(data: pd.DataFrame) -> pd.DataFrame:
    """Return monthly MoM and YoY growth columns for revenue, orders, and AOV."""
    metrics = monthly_metrics(data)
    growth_columns = [col for col in metrics if col.endswith("_mom_growth") or col.endswith("_yoy_growth")]
    return metrics[growth_columns]


def yearly_revenue(data: pd.DataFrame) -> pd.Series:
    """Return valid-order revenue indexed by year."""
    return yearly_metrics(data)["revenue"]


def yearly_orders(data: pd.DataFrame) -> pd.Series:
    """Return unique valid orders indexed by year."""
    return yearly_metrics(data)["orders"]


def yearly_aov(data: pd.DataFrame) -> pd.Series:
    """Return valid-order AOV indexed by year."""
    return yearly_metrics(data)["aov"]


def yearly_growth(data: pd.DataFrame) -> pd.DataFrame:
    """Return yearly YoY growth columns for revenue, orders, and AOV."""
    metrics = yearly_metrics(data)
    return metrics[[col for col in metrics if col.endswith("_yoy_growth")]]


def _month_dates(metrics: pd.DataFrame) -> pd.DatetimeIndex:
    return metrics.index.to_timestamp() if isinstance(metrics.index, pd.PeriodIndex) else pd.to_datetime(metrics.index)


def monthly_revenue_chart(metrics: pd.DataFrame) -> go.Figure:
    """Create a monthly revenue line chart that marks incomplete edge months."""
    dates = _month_dates(metrics)
    flags = metrics.get("is_incomplete_month", pd.Series(False, index=metrics.index)).fillna(False)
    reasons = metrics.get("incomplete_reason", pd.Series("", index=metrics.index)).fillna("")
    fig = go.Figure(go.Scatter(
        x=dates, y=metrics["revenue"], mode="lines+markers", name="Revenue",
        marker={"symbol": ["circle-open" if flag else "circle" for flag in flags]},
        customdata=reasons,
        hovertemplate="%{x|%b %Y}<br>Revenue: %{y:,.2f}<br>%{customdata}<extra></extra>",
    ))
    fig.update_layout(title="Monthly revenue", xaxis_title="Month", yaxis_title="Revenue", hovermode="x unified")
    return fig


def yearly_revenue_chart(metrics: pd.DataFrame) -> go.Figure:
    """Create a yearly revenue bar chart."""
    incomplete = metrics.get("is_incomplete_year", pd.Series(False, index=metrics.index)).fillna(False)
    colors = ["#f59e0b" if flag else "#2563eb" for flag in incomplete]
    fig = go.Figure(go.Bar(
        x=metrics.index.astype(str), y=metrics["revenue"], marker_color=colors,
        customdata=["incomplete year" if flag else "complete year" for flag in incomplete],
        hovertemplate="%{x}<br>Revenue: %{y:,.2f}<br>%{customdata}<extra></extra>", name="Revenue",
    ))
    fig.update_layout(title="Yearly revenue", xaxis_title="Year", yaxis_title="Revenue")
    return fig


def monthly_orders_chart(metrics: pd.DataFrame) -> go.Figure:
    """Create monthly unique orders bars with a separate color for partial months."""
    dates = _month_dates(metrics)
    flags = metrics.get("is_incomplete_month", pd.Series(False, index=metrics.index)).fillna(False)
    reasons = metrics.get("incomplete_reason", pd.Series("", index=metrics.index)).fillna("")
    colors = ["#f59e0b" if flag else "#2563eb" for flag in flags]
    fig = go.Figure(go.Bar(
        x=dates, y=metrics["orders"], marker_color=colors,
        customdata=reasons, hovertemplate="%{x|%b %Y}<br>Orders: %{y}<br>%{customdata}<extra></extra>",
        name="Orders",
    ))
    fig.update_layout(title="Monthly orders", xaxis_title="Month", yaxis_title="Unique valid orders")
    return fig


def build_trend_charts(data: pd.DataFrame) -> Dict[str, go.Figure]:
    """Build the requested monthly revenue, annual revenue, and monthly orders charts."""
    month_table = monthly_metrics(data)
    year_table = yearly_metrics(data)
    return {
        "monthly_revenue": monthly_revenue_chart(month_table),
        "yearly_revenue": yearly_revenue_chart(year_table),
        "monthly_orders": monthly_orders_chart(month_table),
    }
