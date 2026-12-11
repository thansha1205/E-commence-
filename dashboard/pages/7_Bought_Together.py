"""Bought-together recommendations from valid multi-item orders."""

import streamlit as st

from src.basket import associated_products, association_rule_results, product_options
from src.dashboard import filter_options, filter_sales


st.set_page_config(page_title="Bought Together | E-commerce Dashboard", page_icon="🛍️", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_table
apply_theme()


def load_data():
    """Load cached source data for Bought Together."""
    return load_dashboard_cached()


st.title("Bought Together")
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
    results = association_rule_results(filtered)
except (ValueError, KeyError) as exc:
    st.info(f"Bought-together analysis is unavailable for these records: {exc}")
    st.stop()

st.caption(f"Apriori minimum support: {results['min_support']:.2%} (at least 3 multi-item baskets, with a 0.5% floor for sparse data). Confidence threshold: {results['min_confidence']:.0%}. Support is the share of eligible multi-item orders containing the itemset.")
if results["warning"]:
    st.warning(results["warning"])

choices = product_options(results)
if not choices:
    st.info("No valid orders with two or more distinct products are available for association analysis.")
    st.stop()

selected_label = st.selectbox("Choose a product", list(choices))
selected_product = choices[selected_label]
recommendations = associated_products(results, selected_product, n=10)

if recommendations.empty:
    st.info("No associations met the current support and confidence thresholds for this product.")
else:
    st.subheader(f"Top products associated with {selected_label}")
    render_table(recommendations, column_config={
        "support": st.column_config.NumberColumn(format="percent"),
        "confidence": st.column_config.NumberColumn(format="percent"),
        "lift": st.column_config.NumberColumn(format="%.2f"),
    })
