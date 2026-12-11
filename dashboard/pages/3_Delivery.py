"""Delivery performance dashboard page with shared filter dimensions."""

import streamlit as st

from src.analysis.delivery import analyze_delivery
from src.dashboard import filter_options, filter_sales


st.set_page_config(page_title="Delivery | E-commerce Dashboard", page_icon="🚚", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the Delivery page."""
    return load_dashboard_cached()


st.title("Delivery")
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
    categories = st.multiselect("Category", options["categories"])
    region_levels = options["available_region_levels"]
    region_level = st.selectbox("Region level", region_levels, format_func=str.title) if region_levels else None
    regions = st.multiselect("Region", options["regions"].get(region_level, [])) if region_level else []

filtered = filter_sales(data, date_range, categories, region_level, regions)
if filtered.empty:
    st.info("No sales match the selected filters. Adjust the date, category, or region filters.")
    st.stop()

try:
    analysis = analyze_delivery(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Delivery analysis is unavailable for these records: {exc}")
    st.stop()

delivery_days = analysis["distribution"]["orders"].sum()
if not delivery_days:
    st.info("No completed orders with valid delivery dates match the selected filters.")
    st.stop()

st.subheader("Delivery time distribution")
render_chart(analysis["charts"]["distribution"])

st.subheader("Average delivery days by region and category")
available_breakdowns = []
for level in ("state", "country", "city"):
    if level in analysis["by_region"]:
        available_breakdowns.append((level.title(), analysis["charts"][f"{level}_delivery"], analysis["by_region"][level]))
if not analysis["by_category"].empty:
    available_breakdowns.append(("Category", analysis["charts"]["category_delivery"], analysis["by_category"]))
if available_breakdowns:
    tabs = st.tabs([name for name, _, _ in available_breakdowns])
    for tab, (_, chart, table) in zip(tabs, available_breakdowns):
        with tab:
            render_chart(chart)
            render_table(table)
else:
    st.info("No region or category fields are available for delivery breakdowns.")

st.subheader("Late deliveries")
late = analysis["late"]
if late["available"]:
    st.metric("Late delivery share", f"{late['late_share']:.1%}", help="Delivered after the estimated date; only orders with both actual and estimated dates are counted.")
    st.caption(f"{late['late_orders']:,} late orders out of {late['eligible_orders']:,} with both dates available.")
    region_tables = late["by_region"]
    if region_tables:
        selected_late_level = next((level for level in ("state", "country", "city") if level in region_tables), None)
        if selected_late_level:
            st.caption(f"Late share by {selected_late_level}")
            render_table(region_tables[selected_late_level])
else:
    st.info("Late-delivery share is unavailable because the data has no estimated delivery date field.")

st.subheader("Delivery time and review score")
review = analysis["review"]
if review["available"]:
    render_chart(analysis["charts"]["rating_by_delivery"])
    if review["correlation"] is None:
        st.caption(f"Pearson correlation is undefined for {review['sample_orders']:,} matched orders because the data has insufficient variation.")
    else:
        st.metric("Delivery time / review score correlation (Pearson r)", f"{review['correlation']:.3f}", help="Correlation describes association; it does not show that delivery time causes a change in ratings.")
        st.caption(f"Based on {review['sample_orders']:,} orders with both a delivery duration and review score.")
else:
    st.info("Review-score analysis is unavailable because no rating field is present.")

st.subheader("Insights")
for insight in analysis["insights"]:
    st.write(f"• {insight}")
