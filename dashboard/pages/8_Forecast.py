"""Monthly revenue forecast dashboard with model validation comparison."""

from pathlib import Path
import sys

import streamlit as st

_ROOT_DIR = Path(__file__).resolve().parents[2]
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from src.forecast import forecast_chart, forecast_monthly_revenue
from dashboard.ui import (
    apply_theme,
    load_data_with_sidebar_upload,
    render_chart,
    render_filter_status,
    render_hero,
    render_section,
    render_sidebar_filters,
    render_table,
)


st.set_page_config(page_title="Forecast | E-commerce Dashboard", page_icon="📈", layout="wide")
apply_theme()

render_hero(
    "PREDICTIVE PLANNING",
    "Revenue Forecast",
    "Backtest seasonal baseline, Holt-Winters, and SARIMA models and project future monthly revenue.",
)

try:
    data, source_label = load_data_with_sidebar_upload()
except (FileNotFoundError, ValueError) as exc:
    st.error(f"Could not load sales data: {exc}")
    st.stop()

if data.empty:
    st.info("No sales data found. Upload a dataset in the sidebar or add files under data/raw or data/processed.")
    st.stop()

horizon_box = {}


def _forecast_controls():
    horizon_box["horizon"] = st.slider("Forecast horizon (months)", min_value=3, max_value=6, value=3)


filtered, options, date_range, categories, region_level, regions = render_sidebar_filters(
    data, extra_controls=_forecast_controls
)
horizon = horizon_box["horizon"]
render_filter_status(len(data), len(filtered), source_label, date_range, options, categories, region_level, regions)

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
    render_section("Selected forecast model", f"Best model: {result['best_model']} · Backtest holdout: {result['holdout_months']} complete months · {result['best_model_notes']}")
    render_chart(forecast_chart(result))
    render_section("Forecast values and approximate confidence intervals")
    render_table(result["forecast"], column_config={
        "forecast": st.column_config.NumberColumn("Forecast revenue", format="₹%.2f"),
        "lower_95": st.column_config.NumberColumn("Lower 95%", format="₹%.2f"),
        "upper_95": st.column_config.NumberColumn("Upper 95%", format="₹%.2f"),
    })

render_section("Holdout model comparison", "Lower holdout MAPE wins; MAE breaks ties.")
if result["comparison"].empty:
    st.info("Model comparison is unavailable until enough complete months are available.")
else:
    render_table(result["comparison"], column_config={
        "mae": st.column_config.NumberColumn("MAE", format="₹%.2f"),
        "mape": st.column_config.NumberColumn("MAPE (%)", format="%.2f"),
    })
