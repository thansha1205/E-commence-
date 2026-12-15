"""Delivery performance dashboard page with shared filter dimensions."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.analysis.delivery import analyze_delivery
from dashboard.ui import (
    apply_theme,
    load_data_with_sidebar_upload,
    render_chart,
    render_filter_status,
    render_hero,
    render_insights,
    render_section,
    render_sidebar_filters,
    render_table,
)


st.set_page_config(page_title="Delivery | E-commerce Dashboard", page_icon="🚚", layout="wide")
apply_theme()

render_hero(
    "LOGISTICS & FULFILLMENT",
    "Delivery Performance",
    "Track shipping lead times, late-delivery rates, regional speed, and customer review correlation.",
)

try:
    data, source_label = load_data_with_sidebar_upload()
except (FileNotFoundError, ValueError) as exc:
    st.error(f"Could not load sales data: {exc}")
    st.stop()

if data.empty:
    st.info("No sales data found. Upload a dataset in the sidebar or add files under data/raw or data/processed.")
    st.stop()

filtered, options, date_range, categories, region_level, regions = render_sidebar_filters(data)
render_filter_status(len(data), len(filtered), source_label, date_range, options, categories, region_level, regions)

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

render_section("Delivery time distribution", "Share of fulfilled orders across transit-day buckets.")
render_chart(analysis["charts"]["distribution"])

render_section("Average delivery days by region and category", "Compare fulfillment speed across geographies and product categories.")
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

render_section("Late deliveries", "Orders delivered past their estimated delivery date.")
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

render_section("Delivery time and review score", "Relationship between shipping speed and customer satisfaction ratings.")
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

render_section("Key takeaways")
render_insights(analysis["insights"])
