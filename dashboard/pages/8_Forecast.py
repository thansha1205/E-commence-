"""Monthly revenue forecast dashboard with model validation comparison."""

import streamlit as st

from src.dashboard import filter_options, filter_sales
from src.forecast import forecast_chart, forecast_monthly_revenue


st.set_page_config(page_title="Forecast | E-commerce Dashboard", page_icon="📈", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Load cached source data for the Forecast page."""
    return load_dashboard_cached()


st.title("Revenue forecast")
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
    horizon = st.slider("Forecast horizon (months)", min_value=3, max_value=6, value=3)

filtered = filter_sales(data, date_range, categories, region_level, regions)
if filtered.empty:
    st.info("No sales match the selected filters. Adjust the date, category, or region filters.")
    st.stop()

try:
    result = forecast_monthly_revenue(filtered, horizon=horizon)
except (ValueError, KeyError) as exc:
    st.error(f"Forecast could not be calculated: {exc}")
    st.stop()

st.warning("Limitations: short histories make holdout scores and forecast intervals unstable. Annual seasonality needs at least 2 years (24 complete months) to estimate reliably. The displayed 95% intervals are approximate, not guarantees, and do not account for structural changes.")
if result.get("limitation"):
    st.info(result["limitation"])

if result["forecast"].empty:
    if not result["history"].empty:
        render_chart(forecast_chart(result))
    st.info(result.get("limitation") or "Not enough complete monthly history to produce a forecast.")
else:
    st.caption(f"Selected model: **{result['best_model']}** · Backtest holdout: {result['holdout_months']} complete months · {result['best_model_notes']}")
    render_chart(forecast_chart(result))
    st.subheader("Forecast values and approximate confidence intervals")
    render_table(result["forecast"], column_config={
        "forecast": st.column_config.NumberColumn("Forecast revenue", format="%.2f"),
        "lower_95": st.column_config.NumberColumn("Lower 95%", format="%.2f"),
        "upper_95": st.column_config.NumberColumn("Upper 95%", format="%.2f"),
    })

st.subheader("Holdout model comparison")
if result["comparison"].empty:
    st.info("Model comparison is unavailable until enough complete months are available.")
else:
    render_table(result["comparison"], column_config={
        "mae": st.column_config.NumberColumn("MAE", format="%.2f"),
        "mape": st.column_config.NumberColumn("MAPE (%)", format="%.2f"),
    })
    st.caption("The best model is selected by lowest holdout MAPE; MAE breaks ties, and is used if MAPE is undefined for all candidates. MAPE excludes holdout months with zero actual revenue.")
