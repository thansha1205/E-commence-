"""Monthly revenue forecasting with holdout model comparison."""

from typing import Dict, List, Optional, Tuple
import warnings

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.statespace.sarimax import SARIMAX


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
MIN_HISTORY_MONTHS = 6
SEASONAL_PERIOD = 12


def monthly_revenue_history(data: pd.DataFrame) -> pd.DataFrame:
    """Aggregate valid revenue by month and remove incomplete edge months.

    Interior months with no observed orders are kept as zero-revenue months.
    The first and last calendar months are retained only if source dates cover
    their first and last calendar days.
    """
    required = {"order_date", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing forecast columns: {sorted(missing)}")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask].copy()
    frame["order_date"] = pd.to_datetime(frame["order_date"], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    frame = frame.loc[frame["order_date"].notna() & frame["revenue"].notna()]
    if frame.empty:
        return pd.DataFrame(columns=["month", "revenue"])
    frame["month"] = frame["order_date"].dt.to_period("M")
    monthly = frame.groupby("month")["revenue"].sum().sort_index()
    all_months = pd.period_range(monthly.index.min(), monthly.index.max(), freq="M")
    monthly = monthly.reindex(all_months, fill_value=0.0)
    first_period, last_period = all_months[0], all_months[-1]
    first_date = frame["order_date"].min().normalize()
    last_date = frame["order_date"].max().normalize()
    if first_date > first_period.start_time.normalize():
        monthly = monthly.drop(first_period)
    if len(monthly) and last_date < last_period.end_time.normalize():
        monthly = monthly.drop(last_period)
    return monthly.rename("revenue").rename_axis("month").reset_index()


def _naive_forecast(train: pd.Series, horizon: int) -> Tuple[np.ndarray, np.ndarray]:
    """Use lag-12 seasonal naive when available, otherwise last observation."""
    fitted = np.full(len(train), np.nan, dtype=float)
    for i in range(len(train)):
        fitted[i] = train.iloc[i - SEASONAL_PERIOD] if i >= SEASONAL_PERIOD else train.iloc[i - 1] if i > 0 else train.iloc[i]
    if len(train) >= SEASONAL_PERIOD:
        future = np.array([train.iloc[len(train) - SEASONAL_PERIOD + (step % SEASONAL_PERIOD)] for step in range(horizon)], dtype=float)
    else:
        future = np.repeat(float(train.iloc[-1]), horizon)
    return future, fitted


def _fit_forecast(model_name: str, train: pd.Series, horizon: int,
                  annual_seasonality: Optional[bool] = None) -> Tuple[np.ndarray, np.ndarray, str]:
    """Fit one candidate and return forecast, in-sample fitted values, notes."""
    if model_name == "Naive seasonal baseline":
        forecast, fitted = _naive_forecast(train, horizon)
        note = "12-month seasonal naive" if len(train) >= SEASONAL_PERIOD else "Last-value fallback; fewer than 12 training months"
        return forecast, fitted, note
    if model_name == "Holt-Winters":
        seasonal_enabled = len(train) >= 2 * SEASONAL_PERIOD if annual_seasonality is None else annual_seasonality
        seasonal = "add" if seasonal_enabled and len(train) >= 2 * SEASONAL_PERIOD else None
        trend = "add" if len(train) >= 6 else None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fitted_model = ExponentialSmoothing(
                train.astype(float), trend=trend, seasonal=seasonal,
                seasonal_periods=SEASONAL_PERIOD if seasonal else None,
                initialization_method="estimated",
            ).fit(optimized=True, use_brute=True)
        fitted = np.asarray(fitted_model.fittedvalues, dtype=float)
        forecast = np.asarray(fitted_model.forecast(horizon), dtype=float)
        note = "Additive trend and annual seasonality" if seasonal else "Trend only; annual seasonality disabled until 24 months"
        return forecast, fitted, note
    if model_name == "SARIMA":
        seasonal = len(train) >= 2 * SEASONAL_PERIOD if annual_seasonality is None else annual_seasonality
        seasonal = seasonal and len(train) >= 2 * SEASONAL_PERIOD
        seasonal_order = (1, 1, 1, SEASONAL_PERIOD) if seasonal else (0, 0, 0, 0)
        order = (1, 1, 1) if len(train) >= 8 else (0, 1, 0)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fitted_model = SARIMAX(
                train.astype(float), order=order, seasonal_order=seasonal_order,
                trend="n", enforce_stationarity=False, enforce_invertibility=False,
            ).fit(disp=False, maxiter=200)
        fitted = np.asarray(fitted_model.fittedvalues, dtype=float)
        forecast = np.asarray(fitted_model.get_forecast(steps=horizon).predicted_mean, dtype=float)
        note = "Seasonal SARIMA (12-month period)" if seasonal else "Non-seasonal ARIMA form; annual seasonality disabled until 24 months"
        return forecast, fitted, note
    raise ValueError(f"Unknown forecast model {model_name!r}.")


def _errors(actual: np.ndarray, predicted: np.ndarray) -> Tuple[float, float]:
    absolute = np.abs(actual - predicted)
    mae = float(np.mean(absolute)) if len(actual) else float("nan")
    nonzero = actual != 0
    mape = float(np.mean(absolute[nonzero] / np.abs(actual[nonzero])) * 100) if nonzero.any() else float("nan")
    return mae, mape


def compare_forecast_models(history: pd.DataFrame) -> Dict[str, object]:
    """Backtest baseline, Holt-Winters, and SARIMA using a recent holdout.

    The holdout is 3–6 months where possible and always leaves at least three
    months for training. Models that fail to fit are reported with a status.
    """
    series = pd.Series(history["revenue"].to_numpy(dtype=float), index=pd.PeriodIndex(history["month"], freq="M"))
    if len(series) < MIN_HISTORY_MONTHS:
        return {"comparison": pd.DataFrame(columns=["model", "mae", "mape", "status", "notes"]), "holdout_months": 0, "reason": f"At least {MIN_HISTORY_MONTHS} complete months are required for a holdout comparison; found {len(series)}."}
    holdout = min(6, max(3, int(round(len(series) * 0.2))))
    holdout = min(holdout, len(series) - 3)
    train, actual = series.iloc[:-holdout], series.iloc[-holdout:]
    annual_seasonality = len(train) >= 2 * SEASONAL_PERIOD
    rows = []
    for name in ("Naive seasonal baseline", "Holt-Winters", "SARIMA"):
        if name == "SARIMA" and len(train) < 8:
            rows.append({"model": name, "mae": np.nan, "mape": np.nan, "status": "Skipped", "notes": "Needs at least 8 training months; seasonal form needs 24."})
            continue
        try:
            forecast, _, note = _fit_forecast(name, train, holdout, annual_seasonality=annual_seasonality)
            mae, mape = _errors(actual.to_numpy(), forecast)
            rows.append({"model": name, "mae": mae, "mape": mape, "status": "Compared", "notes": note})
        except Exception as exc:  # Model-specific numerical failures should not block other candidates.
            rows.append({"model": name, "mae": np.nan, "mape": np.nan, "status": "Failed", "notes": str(exc)[:200]})
    comparison = pd.DataFrame(rows)
    usable = comparison.loc[comparison["status"].eq("Compared")].copy()
    if usable.empty:
        return {"comparison": comparison, "holdout_months": holdout, "reason": "No candidate model could be evaluated successfully."}
    usable["_selection_mape"] = usable["mape"].fillna(np.inf)
    usable["_selection_mae"] = usable["mae"].fillna(np.inf)
    best = usable.sort_values(["_selection_mape", "_selection_mae"], kind="stable").iloc[0]["model"]
    return {"comparison": comparison, "holdout_months": holdout, "best_model": best,
            "annual_seasonality": annual_seasonality, "reason": None}


def forecast_monthly_revenue(data: pd.DataFrame, horizon: int = 3) -> Dict[str, object]:
    """Compare candidates, select by holdout MAPE, refit, and forecast revenue.

    Forecast intervals are approximate 95% residual-based intervals and are
    clipped at zero because negative revenue is not meaningful.
    """
    if not 3 <= horizon <= 6:
        raise ValueError("Forecast horizon must be between 3 and 6 months.")
    history = monthly_revenue_history(data)
    if len(history) < MIN_HISTORY_MONTHS:
        return {"history": history, "forecast": pd.DataFrame(columns=["month", "forecast", "lower_95", "upper_95"]),
                "comparison": pd.DataFrame(columns=["model", "mae", "mape", "status", "notes"]),
                "best_model": None, "holdout_months": 0,
                "limitation": f"Only {len(history)} complete months are available. At least {MIN_HISTORY_MONTHS} are required for the requested holdout comparison."}
    comparison_result = compare_forecast_models(history)
    if comparison_result.get("reason") or "best_model" not in comparison_result:
        return {"history": history, "forecast": pd.DataFrame(columns=["month", "forecast", "lower_95", "upper_95"]),
                "comparison": comparison_result["comparison"], "best_model": None,
                "holdout_months": comparison_result["holdout_months"], "limitation": comparison_result.get("reason")}
    series = pd.Series(history["revenue"].to_numpy(dtype=float), index=pd.PeriodIndex(history["month"], freq="M"))
    best = comparison_result["best_model"]
    forecast_values, fitted_values, note = _fit_forecast(best, series, horizon,
                                                         annual_seasonality=comparison_result.get("annual_seasonality"))
    residuals = series.to_numpy(dtype=float) - fitted_values
    residuals = residuals[np.isfinite(residuals)]
    sigma = float(np.std(residuals, ddof=1)) if len(residuals) > 1 else 0.0
    steps = np.arange(1, horizon + 1, dtype=float)
    margin = 1.96 * sigma * np.sqrt(steps)
    forecast_values = np.maximum(forecast_values, 0.0)
    future_months = pd.period_range(series.index[-1] + 1, periods=horizon, freq="M")
    forecast = pd.DataFrame({
        "month": future_months,
        "forecast": forecast_values,
        "lower_95": np.maximum(forecast_values - margin, 0.0),
        "upper_95": forecast_values + margin,
    })
    limitation_parts = []
    if not comparison_result.get("annual_seasonality"):
        limitation_parts.append("The backtest training window had fewer than 24 complete months, so annual seasonality was disabled for Holt-Winters and SARIMA; the naive baseline used a 12-month lag only when that many training months were available.")
    limitation_parts.append("The 95% intervals are approximate and based on in-sample residual variation; holdout errors and forecasts are uncertain, especially with short histories or structural changes.")
    return {"history": history, "forecast": forecast, "comparison": comparison_result["comparison"],
            "best_model": best, "best_model_notes": note,
            "annual_seasonality": comparison_result.get("annual_seasonality", False),
            "holdout_months": comparison_result["holdout_months"],
            "limitation": " ".join(limitation_parts)}


def forecast_chart(result: Dict[str, object]) -> go.Figure:
    """Plot completed monthly history, forecast, and approximate 95% interval."""
    history = result["history"].copy()
    forecast = result["forecast"].copy()
    history["month"] = pd.PeriodIndex(history["month"], freq="M").to_timestamp()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=history["month"], y=history["revenue"], mode="lines+markers", name="History", line={"color": "#2563eb"}))
    if not forecast.empty:
        dates = pd.PeriodIndex(forecast["month"], freq="M").to_timestamp()
        fig.add_trace(go.Scatter(x=dates, y=forecast["upper_95"], mode="lines", line={"width": 0}, showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=dates, y=forecast["lower_95"], mode="lines", line={"width": 0}, fill="tonexty", fillcolor="rgba(249, 115, 22, 0.18)", name="Approx. 95% interval", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=dates, y=forecast["forecast"], mode="lines+markers", name=f"Forecast ({result['best_model']})", line={"color": "#f97316", "dash": "dash"}))
    fig.update_layout(title="Monthly revenue forecast", xaxis_title="Month", yaxis_title="Revenue", hovermode="x unified")
    return fig
