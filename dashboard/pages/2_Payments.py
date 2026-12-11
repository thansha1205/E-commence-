"""Payment performance page with the dashboard's shared filter dimensions."""

import streamlit as st

from src.analysis.payments import analyze_payments
from src.dashboard import filter_options, filter_sales


st.set_page_config(page_title="Payments | E-commerce Dashboard", page_icon="💳", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the Payments page."""
    return load_dashboard_cached()


st.title("Payments")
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
    analysis = analyze_payments(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Payment analysis is unavailable for these records: {exc}")
    st.stop()

summary = analysis["summary"]
if summary.empty:
    st.info("No payment records match the selected filters.")
    st.stop()

st.subheader("Payment method performance")
render_table(summary, column_config={
    "revenue": st.column_config.NumberColumn(format="%.2f"),
    "aov": st.column_config.NumberColumn(format="%.2f"),
    "revenue_share": st.column_config.NumberColumn(format="percent"),
    "order_share": st.column_config.NumberColumn(format="percent"),
    "installment_usage_rate": st.column_config.NumberColumn(format="percent"),
})
render_chart(analysis["revenue_chart"])

st.subheader("Payment method trend over time")
if analysis["trend"].empty:
    st.info("No dated payment records are available for the trend chart.")
else:
    render_chart(analysis["trend_chart"])

st.subheader("Insights")
for insight in analysis["insights"]:
    st.write(f"• {insight}")
