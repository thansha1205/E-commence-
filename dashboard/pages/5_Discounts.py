"""Discount performance dashboard using shared dashboard filters."""

import streamlit as st

from src.analysis.discounts import analyze_discounts
from src.dashboard import filter_options, filter_sales


st.set_page_config(page_title="Discounts | E-commerce Dashboard", page_icon="🏷️", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the Discounts page."""
    return load_dashboard_cached()


st.title("Discounts")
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
    analysis = analyze_discounts(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Discount analysis is unavailable for these records: {exc}")
    st.stop()

st.caption("Discount buckets: None = 0%; Low = greater than 0% through 10%; Medium = above 10% through 25%; High = above 25%. Overall orders are assigned using their quantity-weighted average line discount.")
st.info(analysis["assumption"])

st.subheader("Performance by discount level")
render_chart(analysis["chart"])
render_table(analysis["summary"], column_config={
    "average_discount_pct": st.column_config.NumberColumn("Average discount", format="percent"),
    "revenue_share": st.column_config.NumberColumn("Revenue share", format="percent"),
    "aov": st.column_config.NumberColumn("AOV", format="%.2f"),
})

st.subheader("Discount effect by category")
if analysis["by_category"].empty:
    st.info("No category field is available for this selection.")
else:
    render_chart(analysis["category_chart"])
    render_table(analysis["by_category"], column_config={
        "average_discount_pct": st.column_config.NumberColumn("Average discount", format="percent"),
        "aov": st.column_config.NumberColumn("AOV", format="%.2f"),
    })

st.subheader("Insights")
for insight in analysis["insights"]:
    st.write(f"• {insight}")
