"""Cancellation and returns dashboard using shared dashboard filters."""

import streamlit as st

from src.analysis.returns import analyze_returns
from src.dashboard import filter_options, filter_sales


st.set_page_config(page_title="Returns | E-commerce Dashboard", page_icon="↩️", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the Returns page."""
    return load_dashboard_cached()


st.title("Cancellations and returns")
try:
    data = load_data()
except (FileNotFoundError, ValueError) as exc:
    st.error(f"Could not load sales data: {exc}")
    st.stop()

if data.empty:
    st.info("No sales data found. Add source files under data/raw or data/processed.")
    st.stop()

options = filter_options(data)
with st.sidebar:
    st.header("Filters")
    if options["date_min"] is not None:
        chosen_dates = st.date_input("Date range", value=(options["date_min"], options["date_max"]), min_value=options["date_min"], max_value=options["date_max"])
        date_range = tuple(chosen_dates) if isinstance(chosen_dates, (tuple, list)) and len(chosen_dates) == 2 else None
    else:
        st.caption("No usable order dates found.")
        date_range = None
    categories_filter = st.multiselect("Category", options["categories"])
    region_levels = options["available_region_levels"]
    region_level = st.selectbox("Region level", region_levels, format_func=str.title) if region_levels else None
    regions_filter = st.multiselect("Region", options["regions"].get(region_level, [])) if region_level else []

filtered = filter_sales(data, date_range, categories_filter, region_level, regions_filter)
if filtered.empty:
    st.info("No sales match the selected filters. Adjust the date, category, or region filters.")
    st.stop()

try:
    analysis = analyze_returns(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Cancellation and return analysis is unavailable for these records: {exc}")
    st.stop()

st.caption("Rates use distinct orders. Cancellation rate = cancelled ÷ non-failed orders; return rate = returned ÷ non-failed, non-cancelled orders. Revenue lost is the recorded revenue on cancelled or returned orders. No PROJECT_DETAILS.md was present in the repository, so these definitions are used until the project definitions are available.")
overall = analysis["overall"]
cards = st.columns(4)
cards[0].metric("Cancellation rate", f"{overall['cancellation_rate']:.1%}")
cards[1].metric("Return rate", f"{overall['return_rate']:.1%}")
cards[2].metric("Cancelled revenue lost", f"{overall['cancellation_revenue_lost']:,.2f}")
cards[3].metric("Returned revenue lost", f"{overall['return_revenue_lost']:,.2f}")

st.subheader("Monthly rates and revenue lost")
if analysis["monthly"].empty:
    st.info("Monthly analysis is unavailable because no usable order dates were found.")
else:
    left, right = st.columns(2)
    render_chart(analysis["charts"]["monthly_rates"], area=left)
    render_chart(analysis["charts"]["revenue_lost"], area=right)
    render_table(analysis["monthly"])

st.subheader("By category")
if analysis["categories"].empty:
    st.info("No category field is available for this selection.")
else:
    render_table(analysis["categories"])

st.subheader("By region")
if analysis["regions"]:
    region_tabs = st.tabs([level.title() for level in analysis["regions"]])
    for tab, (level, table) in zip(region_tabs, analysis["regions"].items()):
        with tab:
            render_table(table)
else:
    st.info("No city, state, or country fields are available for this selection.")

st.subheader("Insights")
for insight in analysis["insights"]:
    st.write(f"• {insight}")
