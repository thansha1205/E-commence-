"""RFM segmentation dashboard with customer-level CSV export."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.rfm import analyze_rfm, get_reference_date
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


st.set_page_config(page_title="RFM | E-commerce Dashboard", page_icon="👥", layout="wide")
apply_theme()

render_hero(
    "CUSTOMER SEGMENTATION",
    "RFM Customer Segments",
    "Score buyers by Recency, Frequency, and Monetary value to guide retention and reactivation.",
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

render_section("Customer segments", "Customer headcount and revenue contribution by RFM segment.")
left, right = st.columns(2)
render_chart(result["segment_size_chart"], area=left)
render_chart(result["segment_revenue_chart"], area=right)
render_table(result["segments"], column_config={
    "revenue_share": st.column_config.NumberColumn("Revenue share", format="percent"),
    "average_recency": st.column_config.NumberColumn("Average recency (days)", format="%.1f"),
    "average_frequency": st.column_config.NumberColumn("Average frequency", format="%.2f"),
    "average_monetary": st.column_config.NumberColumn("Average monetary", format="₹%.2f"),
})

render_section("Customer-level RFM", "Inspect individual scores or export the full customer table.")
render_table(rfm)
st.download_button(
    "Download customer segments CSV",
    data=rfm.to_csv(index=False).encode("utf-8"),
    file_name="customer_rfm_segments.csv",
    mime="text/csv",
)

render_section("Marketing suggestions", "Recommended retention actions tailored to each segment.")
for row in result["segments"].itertuples(index=False):
    st.markdown(f'<div class="insight-card"><strong>{row.segment}:</strong> {row.marketing_suggestion}</div>', unsafe_allow_html=True)

render_section("Key takeaways")
render_insights(result["insights"])
