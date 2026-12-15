"""Discount performance dashboard using shared dashboard filters."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.analysis.discounts import analyze_discounts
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


st.set_page_config(page_title="Discounts | E-commerce Dashboard", page_icon="🏷️", layout="wide")
apply_theme()

render_hero(
    "PRICING & PROMOTIONS",
    "Discount Impact",
    "Compare order volume, revenue share, and AOV across discount tiers and categories.",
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
    analysis = analyze_discounts(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Discount analysis is unavailable for these records: {exc}")
    st.stop()

st.caption("Discount buckets: None = 0%; Low = >0–10%; Medium = >10–25%; High = >25%. Orders are grouped by quantity-weighted average line discount.")
st.info(analysis["assumption"])

render_section("Performance by discount level", "Compare revenue share and average order value across discount tiers.")
render_chart(analysis["chart"])
render_table(analysis["summary"], column_config={
    "average_discount_pct": st.column_config.NumberColumn("Average discount", format="percent"),
    "revenue_share": st.column_config.NumberColumn("Revenue share", format="percent"),
    "aov": st.column_config.NumberColumn("AOV", format="₹%.2f"),
})

render_section("Discount effect by category", "See how promotional depth interacts with category demand.")
if analysis["by_category"].empty:
    st.info("No category field is available for this selection.")
else:
    render_chart(analysis["category_chart"])
    render_table(analysis["by_category"], column_config={
        "average_discount_pct": st.column_config.NumberColumn("Average discount", format="percent"),
        "aov": st.column_config.NumberColumn("AOV", format="₹%.2f"),
    })

render_section("Key takeaways")
render_insights(analysis["insights"])
