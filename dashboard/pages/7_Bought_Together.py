"""Bought-together recommendations from valid multi-item orders."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.basket import associated_products, association_rule_results, product_options
from dashboard.ui import (
    apply_theme,
    load_data_with_sidebar_upload,
    render_filter_status,
    render_hero,
    render_section,
    render_sidebar_filters,
    render_table,
)


st.set_page_config(page_title="Bought Together | E-commerce Dashboard", page_icon="🛍️", layout="wide")
apply_theme()

render_hero(
    "MARKET BASKET ANALYSIS",
    "Frequently Bought Together",
    "Discover cross-sell product bundles using Apriori association rules ranked by lift.",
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

render_section("Product affinity lookup", "Select a product to view its strongest co-purchase recommendations.")
selected_label = st.selectbox("Choose a product", list(choices))
selected_product = choices[selected_label]
recommendations = associated_products(results, selected_product, n=10)

if recommendations.empty:
    st.info("No associations met the current support and confidence thresholds for this product.")
else:
    render_section(f"Top products associated with {selected_label}")
    render_table(recommendations, column_config={
        "support": st.column_config.NumberColumn(format="percent"),
        "confidence": st.column_config.NumberColumn(format="percent"),
        "lift": st.column_config.NumberColumn(format="%.2f"),
    })
