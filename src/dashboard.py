"""Dashboard data loading, filtering, and analysis orchestration."""

from typing import Dict, Optional, Sequence, Tuple

import pandas as pd
from src.analysis import customers, geo, payments, products, trends
from src.clean_data import clean_table
from src.config import PROCESSED_DATA_DIR, RAW_DATA_DIR
from src.kpis import calculate_kpis
from src.load_data import load_all_data


DATE_COLUMNS = ("order_date", "date", "order_timestamp")
CATEGORY_COLUMNS = ("category", "product_category", "category_name")
REGION_COLUMNS = {"state": ("state", "province", "region", "state_province"), "country": ("country", "country_name")}


def _find_column(frame: pd.DataFrame, candidates: Sequence[str]) -> Optional[str]:
    return next((column for column in candidates if column in frame.columns), None)


def load_dashboard_data() -> pd.DataFrame:
    """Load a prepared table, or clean a raw table, choosing the largest usable one."""
    processed = {}
    if PROCESSED_DATA_DIR.exists():
        processed = load_all_data(PROCESSED_DATA_DIR)
    candidates = [(name, frame) for name, frame in processed.items() if name.endswith("_cleaned") and {"order_id", "revenue"}.issubset(frame.columns)]
    if not candidates:
        candidates = [(name, frame) for name, frame in processed.items() if {"order_id", "revenue"}.issubset(frame.columns) and not name.endswith("_quarantine")]
    if not candidates:
        raw = load_all_data(RAW_DATA_DIR)
        candidates = []
        for name, frame in raw.items():
            if {"order_id", "revenue"}.issubset(frame.columns):
                prepared = frame.copy()
                if "is_valid_order" not in prepared.columns and "order_status" not in prepared.columns:
                    prepared["is_valid_order"] = True
                candidates.append((name, prepared))
            else:
                cleaned = clean_table(frame, name).cleaned
                if {"order_id", "revenue"}.issubset(cleaned.columns):
                    candidates.append((name, cleaned))
    if not candidates:
        return pd.DataFrame()
    # Prefer the table with the most sales rows and all core dashboard dimensions.
    name, frame = max(candidates, key=lambda item: (len(item[1]), sum(col in item[1].columns for col in ("order_date", "customer_id", "product_id", "category"))))
    return frame.reset_index(drop=True)


def filter_options(data: pd.DataFrame) -> Dict[str, object]:
    """Return date bounds and available category/state/country options for widgets."""
    date_col = _find_column(data, DATE_COLUMNS)
    dates = pd.to_datetime(data[date_col], errors="coerce") if date_col else pd.Series(dtype="datetime64[ns]")
    valid_dates = dates.dropna()
    category_col = _find_column(data, CATEGORY_COLUMNS)
    categories = sorted(data[category_col].dropna().astype(str).str.strip().loc[lambda s: s.ne("")].unique().tolist()) if category_col else []
    regions = {}
    for level, choices in REGION_COLUMNS.items():
        column = _find_column(data, choices)
        regions[level] = sorted(data[column].dropna().astype(str).str.strip().loc[lambda s: s.ne("")].unique().tolist()) if column else []
    return {"date_min": valid_dates.min().date() if len(valid_dates) else None, "date_max": valid_dates.max().date() if len(valid_dates) else None,
            "categories": categories, "regions": regions,
            "available_region_levels": [level for level, values in regions.items() if values]}


def filter_sales(data: pd.DataFrame, date_range: Optional[Tuple[object, object]] = None,
                 selected_categories: Optional[Sequence[str]] = None,
                 region_level: Optional[str] = None,
                 selected_regions: Optional[Sequence[str]] = None) -> pd.DataFrame:
    """Apply dashboard filters and return the corresponding sales rows."""
    frame = data.copy()
    date_col = _find_column(frame, DATE_COLUMNS)
    if date_range and date_col:
        dates = pd.to_datetime(frame[date_col], errors="coerce")
        start = pd.Timestamp(date_range[0])
        end = pd.Timestamp(date_range[1]) + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
        frame = frame.loc[dates.between(start, end, inclusive="both")]
    category_col = _find_column(frame, CATEGORY_COLUMNS)
    if selected_categories and category_col:
        frame = frame.loc[frame[category_col].astype("string").isin(selected_categories)]
    if region_level and selected_regions:
        column = _find_column(frame, REGION_COLUMNS.get(region_level, ()))
        if column:
            frame = frame.loc[frame[column].astype("string").isin(selected_regions)]
    return frame.reset_index(drop=True)


def dashboard_analysis(data: pd.DataFrame) -> Dict[str, object]:
    """Calculate all dashboard KPIs, tables, and figures on a filtered frame."""
    if data.empty:
        return {"empty": True}
    kpis = calculate_kpis(data)
    if kpis["total_orders"] == 0:
        return {"empty": True}
    output: Dict[str, object] = {"empty": False, "kpis": kpis}
    try:
        output["monthly"] = trends.monthly_metrics(data)
        output["yearly"] = trends.yearly_metrics(data)
        output["trend_charts"] = trends.build_trend_charts(data)
    except (ValueError, KeyError) as exc:
        output["trend_error"] = str(exc)
    try:
        output["top_products"] = products.top_products_by_revenue(data, n=10)
        output["categories"] = products.categories_by_revenue(data)
        output["product_charts"] = {
            "top_products": products.top_products_chart(output["top_products"]),
            "top_categories": products.top_categories_chart(output["categories"]),
        }
    except (ValueError, KeyError) as exc:
        output["product_error"] = str(exc)
    try:
        geo_metrics = geo.geography_metrics(data)
        output["geo_metrics"] = geo_metrics
        output["geo_charts"] = geo.build_geography_charts(data, n=10)
    except (ValueError, KeyError) as exc:
        output["geo_error"] = str(exc)
    try:
        customer_metrics = customers.monthly_customer_metrics(data)
        output["customer_metrics"] = customer_metrics
        if not customer_metrics.empty:
            output["customer_chart"] = customers.monthly_customer_chart(customer_metrics)
            output["customer_overall"] = customers.repeat_purchase_metrics(data)
            output["customer_insights"] = customers.customer_insights(customer_metrics, output["customer_overall"])
    except (ValueError, KeyError) as exc:
        output["customer_error"] = str(exc)
    try:
        output["payments"] = payments.analyze_payments(data)
    except (ValueError, KeyError) as exc:
        output["payments_error"] = str(exc)
    return output
