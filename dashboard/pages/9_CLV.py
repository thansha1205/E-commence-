"""Customer lifetime value dashboard and cohort retention."""

import streamlit as st

from src.clv import analyze_clv
from src.dashboard import filter_options, filter_sales


st.set_page_config(page_title="CLV | E-commerce Dashboard", page_icon="💎", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the CLV page."""
    return load_dashboard_cached()


st.title("Customer lifetime value")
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
        date_range = None
    categories = st.multiselect("Category", options["categories"])
    levels = options["available_region_levels"]
    region_level = st.selectbox("Region level", levels, format_func=str.title) if levels else None
    regions = st.multiselect("Region", options["regions"].get(region_level, [])) if region_level else []
    horizon = st.slider("Predictive CLV horizon (months)", 6, 12, 6)

filtered = filter_sales(data, date_range, categories, region_level, regions)
if filtered.empty:
    st.info("No sales match the selected filters.")
    st.stop()
try:
    result = analyze_clv(filtered, predictive_months=horizon)
except (ValueError, KeyError) as exc:
    st.info(f"CLV analysis is unavailable for these records: {exc}")
    st.stop()

st.write("Historical CLV is each customer's total valid revenue in the selected data. Formula CLV extends observed purchase patterns using stated lifespan and frequency assumptions; it is an estimate, not guaranteed future revenue.")
st.info(result["formula_assumptions"])

if result["customers"].empty:
    st.info("No valid customer orders match the selected filters.")
    st.stop()

st.subheader("CLV by RFM segment")
render_chart(result["charts"]["segment_clv"])
render_table(result["segments"])

st.subheader("Top 20 customers")
render_chart(result["charts"]["top_customers"])
render_table(result["top_customers"])

st.subheader("Acquisition-month cohorts")
st.caption("Each cohort groups customers by the month of their first valid order. Historical revenue and average historical CLV are shown for the selected observation window.")
render_table(result["cohorts"])

st.subheader("Cohort retention")
st.caption("Each heatmap cell is the share of a cohort that placed at least one order in that many months after acquisition. Recent cohorts have fewer observable months.")
render_chart(result["charts"]["retention"])

st.subheader(f"Predictive CLV ({horizon} months)")
if result["predictive"]["available"]:
    st.write(result["predictive"]["note"])
    render_table(result["predictive"]["customers"].sort_values("predictive_clv", ascending=False).head(20))
else:
    st.info(result["predictive"]["reason"])

st.subheader("Plain-English interpretation")
st.write("Historical CLV is what customers have already spent. Formula CLV projects what that spending pace could imply over an assumed lifespan. Predictive CLV, when available, estimates future transactions and average spend from past purchase timing and value. Cohort retention shows whether customers return after their first-purchase month; it does not explain why they return or leave.")
