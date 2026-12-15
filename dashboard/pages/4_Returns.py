"""Cancellation and returns dashboard using shared dashboard filters."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.analysis.returns import analyze_returns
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


st.set_page_config(page_title="Returns | E-commerce Dashboard", page_icon="↩️", layout="wide")
apply_theme()

render_hero(
    "ORDER QUALITY & LOSS",
    "Cancellations & Returns",
    "Monitor cancellation rates, return rates, and associated revenue loss across categories and regions.",
)

try:
    data, source_label = load_data_with_sidebar_upload()
except (FileNotFoundError, ValueError) as exc:
    st.error(f"Could not load sales data: {exc}")
    st.stop()

if data.empty:
    st.info("No sales data found. Upload a dataset in the sidebar or add files under data/raw or data/processed.")
    st.stop()

filtered, options, date_range, categories_filter, region_level, regions_filter = render_sidebar_filters(data)
render_filter_status(len(data), len(filtered), source_label, date_range, options, categories_filter, region_level, regions_filter)

if filtered.empty:
    st.info("No sales match the selected filters. Adjust the date, category, or region filters.")
    st.stop()

try:
    analysis = analyze_returns(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Cancellation and return analysis is unavailable for these records: {exc}")
    st.stop()

st.caption("Rates use distinct orders. Cancellation rate = cancelled ÷ non-failed orders; return rate = returned ÷ non-failed, non-cancelled orders. Revenue lost is the recorded revenue on cancelled or returned orders.")
overall = analysis["overall"]
render_kpi_grid([
    {
        "label": "Cancellation Rate",
        "value": f"{overall['cancellation_rate']:.1%}",
        "accent": "#F59E0B",
    },
    {
        "label": "Return Rate",
        "value": f"{overall['return_rate']:.1%}",
        "accent": "#EC4899",
    },
    {
        "label": "Cancelled Revenue Lost",
        "value": f"₹{overall['cancellation_revenue_lost']:,.2f}",
        "accent": "#2563EB",
    },
    {
        "label": "Returned Revenue Lost",
        "value": f"₹{overall['return_revenue_lost']:,.2f}",
        "accent": "#0EA5E9",
    },
])

render_section("Monthly rates and revenue lost", "Track monthly fluctuations in cancellations, returns, and lost order value.")
if analysis["monthly"].empty:
    st.info("Monthly analysis is unavailable because no usable order dates were found.")
else:
    left, right = st.columns(2)
    render_chart(analysis["charts"]["monthly_rates"], area=left)
    render_chart(analysis["charts"]["revenue_lost"], area=right)
    render_table(analysis["monthly"])

render_section("By category", "Identify product categories driving cancellations or returns.")
if analysis["categories"].empty:
    st.info("No category field is available for this selection.")
else:
    render_table(analysis["categories"])

render_section("By region", "Compare cancellation and return rates across markets.")
if analysis["regions"]:
    region_tabs = st.tabs([level.title() for level in analysis["regions"]])
    for tab, (level, table) in zip(region_tabs, analysis["regions"].items()):
        with tab:
            render_table(table)
else:
    st.info("No city, state, or country fields are available for this selection.")

render_section("Key takeaways")
render_insights(analysis["insights"])
