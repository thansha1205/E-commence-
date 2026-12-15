"""Streamlit dashboard entry point for e-commerce sales analytics."""

from pathlib import Path
import sys
from typing import Dict, Optional, Tuple

import pandas as pd
import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[1]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.dashboard import dashboard_analysis
from dashboard.ui import (
    apply_theme,
    load_data_with_sidebar_upload,
    render_chart,
    render_filter_status,
    render_hero,
    render_insights,
    render_kpi_grid,
    render_section,
    render_sidebar_filters,
    render_table,
)


st.set_page_config(page_title="E-Commerce Sales Intelligence", page_icon="📊", layout="wide")
apply_theme()


def load_data():
    """Load source or uploaded sales data."""
    data, _ = load_data_with_sidebar_upload()
    return data


def _mom_trend(monthly: Optional[pd.DataFrame], column: str) -> Tuple[Optional[str], Optional[str]]:
    """Return formatted latest complete-month MoM trend if supported by the data."""
    if monthly is None or monthly.empty or column not in monthly.columns:
        return None, None
    complete = monthly.loc[~monthly["is_incomplete_month"]] if "is_incomplete_month" in monthly.columns else monthly
    valid = complete[column].dropna()
    if valid.empty:
        return None, None
    value = float(valid.iloc[-1]) * 100
    direction = "up" if value > 0 else "down" if value < 0 else "neutral"
    return f"{value:+.1f}% MoM", direction


def _customer_mom_trend(
    monthly: Optional[pd.DataFrame], customer_metrics: Optional[pd.DataFrame]
) -> Tuple[Optional[str], Optional[str]]:
    """Return latest complete-month customer count MoM change when supported."""
    if customer_metrics is None or customer_metrics.empty or "customers" not in customer_metrics.columns:
        return None, None
    if monthly is not None and not monthly.empty and "is_incomplete_month" in monthly.columns:
        complete_periods = monthly.loc[~monthly["is_incomplete_month"]].index
        series = customer_metrics.loc[customer_metrics.index.isin(complete_periods), "customers"]
    else:
        series = customer_metrics["customers"]
    if len(series) < 2 or series.iloc[-2] == 0:
        return None, None
    value = (float(series.iloc[-1]) / float(series.iloc[-2]) - 1.0) * 100
    direction = "up" if value > 0 else "down" if value < 0 else "neutral"
    return f"{value:+.1f}% MoM", direction


def main():
    """Render the filtered overview dashboard."""
    render_hero(
        "REVENUE & COMMERCE ANALYTICS",
        "E-Commerce Sales Intelligence",
        "Track revenue momentum, valid order volume, customer acquisition, and category performance across markets.",
    )
    try:
        data, source_label = load_data_with_sidebar_upload()
    except (FileNotFoundError, ValueError) as exc:
        st.error(f"Could not load sales data: {exc}")
        st.info("Upload a dataset in the sidebar or add files under data/raw or data/processed.")
        return
    if data.empty:
        st.info("No sales data found. Upload a CSV, Excel, JSON, or Parquet file in the sidebar.")
        return

    filtered, options, date_range, categories, region_level, regions = render_sidebar_filters(data)
    render_filter_status(len(data), len(filtered), source_label, date_range, options, categories, region_level, regions)

    if filtered.empty:
        st.info("No sales match the selected filters. Click Reset Filters or adjust the sidebar filters.")
        return

    try:
        analysis = dashboard_analysis(filtered)
    except (KeyError, ValueError) as exc:
        st.error(f"The selected data cannot be analyzed: {exc}")
        return
    if analysis.get("empty"):
        st.info("No valid orders match the selected filters. Adjust the filters and try again.")
        return

    render_section("Sales overview", "A high-level snapshot of valid-order revenue, order volume, and buyer reach.")
    kpis = analysis["kpis"]
    monthly = analysis.get("monthly")
    rev_trend, rev_dir = _mom_trend(monthly, "revenue_mom_growth")
    ord_trend, ord_dir = _mom_trend(monthly, "orders_mom_growth")
    aov_trend, aov_dir = _mom_trend(monthly, "aov_mom_growth")
    cust_trend, cust_dir = _customer_mom_trend(monthly, analysis.get("customer_metrics"))

    render_kpi_grid([
        {
            "label": "Total Revenue",
            "value": f"₹{kpis['total_revenue']:,.2f}",
            "accent": "#2563EB",
            "trend_text": rev_trend,
            "trend_direction": rev_dir,
        },
        {
            "label": "Valid Orders",
            "value": f"{kpis['total_orders']:,}",
            "accent": "#0EA5E9",
            "trend_text": ord_trend,
            "trend_direction": ord_dir,
        },
        {
            "label": "Active Customers",
            "value": f"{kpis['total_customers']:,}",
            "accent": "#6366F1",
            "trend_text": cust_trend,
            "trend_direction": cust_dir,
        },
        {
            "label": "Average Order Value",
            "value": f"₹{kpis['average_order_value']:,.2f}",
            "accent": "#10B981",
            "trend_text": aov_trend,
            "trend_direction": aov_dir,
        },
    ])

    render_section("Monthly trend and yearly summary", "Revenue trajectory across complete and partial calendar periods.")
    if "trend_error" in analysis:
        st.info(f"Trend charts are unavailable: {analysis['trend_error']}")
    elif "monthly_revenue" in analysis["trend_charts"]:
        render_chart(analysis["trend_charts"]["monthly_revenue"])
        render_table(analysis["yearly"].reset_index())

    render_section("Products and categories", "Top revenue-generating SKUs and category share breakdown.")
    if "product_error" in analysis:
        st.info(f"Product charts are unavailable: {analysis['product_error']}")
    else:
        left, right = st.columns(2)
        render_chart(analysis["product_charts"]["top_products"], area=left)
        render_chart(analysis["product_charts"]["top_categories"], area=right)

    render_section("Sales by region", "Geographic distribution across cities, states, and countries.")
    if "geo_error" in analysis:
        st.info(f"Regional charts are unavailable: {analysis['geo_error']}")
    elif analysis["geo_charts"]:
        charts = analysis["geo_charts"]
        preferred = [key for key in ("state_revenue", "country_revenue", "city_revenue") if key in charts]
        for key in preferred:
            render_chart(charts[key])
    else:
        st.info("No state or country fields are available for regional analysis.")

    render_section("New vs repeat customers", "Acquisition vs returning buyer activity over time.")
    if "customer_error" in analysis:
        st.info(f"Customer chart is unavailable: {analysis['customer_error']}")
    elif "customer_chart" in analysis:
        render_chart(analysis["customer_chart"])
        overall = analysis["customer_overall"]
        left, right = st.columns(2)
        left.metric("Repeat purchase rate", f"{overall['repeat_purchase_rate']:.1%}")
        right.metric("Average orders per customer", f"{overall['average_orders_per_customer']:.2f}")
        render_insights(analysis["customer_insights"])


if __name__ == "__main__":
    main()
