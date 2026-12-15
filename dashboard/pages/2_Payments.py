"""Payment performance page with the dashboard's shared filter dimensions."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.analysis.payments import analyze_payments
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


st.set_page_config(page_title="Payments | E-commerce Dashboard", page_icon="💳", layout="wide")
apply_theme()

render_hero(
    "PAYMENT ANALYTICS",
    "Payment Methods & Installments",
    "Analyze revenue share, average order value, and installment adoption across payment channels.",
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
    analysis = analyze_payments(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Payment analysis is unavailable for these records: {exc}")
    st.stop()

summary = analysis["summary"]
if summary.empty:
    st.info("No payment records match the selected filters.")
    st.stop()

render_section("Payment method performance", "Order share, revenue contribution, and installment usage by method.")
render_table(summary, column_config={
    "revenue": st.column_config.NumberColumn(format="₹%.2f"),
    "aov": st.column_config.NumberColumn(format="₹%.2f"),
    "revenue_share": st.column_config.NumberColumn(format="percent"),
    "order_share": st.column_config.NumberColumn(format="percent"),
    "installment_usage_rate": st.column_config.NumberColumn(format="percent"),
})
render_chart(analysis["revenue_chart"])

render_section("Payment method trend over time", "Monthly payment mix shifts across the selected date range.")
if analysis["trend"].empty:
    st.info("No dated payment records are available for the trend chart.")
else:
    render_chart(analysis["trend_chart"])

render_section("Key takeaways")
render_insights(analysis["insights"])
