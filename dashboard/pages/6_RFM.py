"""RFM segmentation dashboard with customer-level CSV export."""

import streamlit as st

from src.dashboard import filter_options, filter_sales
from src.rfm import analyze_rfm, get_reference_date


st.set_page_config(page_title="RFM | E-commerce Dashboard", page_icon="👥", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the RFM page."""
    return load_dashboard_cached()


st.title("RFM customer segments")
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
    result = analyze_rfm(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"RFM analysis is unavailable for these records: {exc}")
    st.stop()

rfm = result["customers"]
if rfm.empty:
    st.info("No valid customer orders match the selected filters.")
    st.stop()

max_order_date = rfm["last_order_date"].max()
st.caption(f"Recency reference date: **{get_reference_date(max_order_date)}** (one day after the latest valid order in the filtered data). Frequency counts distinct valid orders; Monetary sums valid order revenue.")

st.subheader("Customer segments")
left, right = st.columns(2)
render_chart(result["segment_size_chart"], area=left)
render_chart(result["segment_revenue_chart"], area=right)
render_table(result["segments"], column_config={
    "revenue_share": st.column_config.NumberColumn("Revenue share", format="percent"),
    "average_recency": st.column_config.NumberColumn("Average recency (days)", format="%.1f"),
    "average_frequency": st.column_config.NumberColumn("Average frequency", format="%.2f"),
    "average_monetary": st.column_config.NumberColumn("Average monetary", format="%.2f"),
})

st.subheader("Customer-level RFM")
render_table(rfm)
st.download_button(
    "Download customer segments CSV",
    data=rfm.to_csv(index=False).encode("utf-8"),
    file_name="customer_rfm_segments.csv",
    mime="text/csv",
)

st.subheader("Marketing suggestions")
for row in result["segments"].itertuples(index=False):
    st.write(f"**{row.segment}:** {row.marketing_suggestion}")

st.subheader("Insights")
for insight in result["insights"]:
    st.write(f"• {insight}")
