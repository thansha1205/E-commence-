"""Revenue, customer, and order analysis by available geographic levels."""

from typing import Dict, List, Optional, Tuple

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
LEVEL_COLUMNS = {
    "city": ("city", "town", "municipality"),
    "state": ("state", "province", "region", "state_province"),
    "country": ("country", "country_name"),
}
CODE_COLUMNS = {
    "state": ("state_code", "state_abbr", "state_abbreviation", "province_code"),
    "country": ("country_code", "country_iso", "iso_country_code", "country_iso3"),
}


def _valid_sales(data: pd.DataFrame) -> pd.DataFrame:
    """Select valid sales rows and ensure the measures needed for aggregation exist."""
    missing = {"order_id", "revenue"}.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required sales columns: {sorted(missing)}")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask].copy()
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    if frame["order_id"].isna().any():
        raise ValueError("Valid sales rows contain missing order_id values.")
    if frame["revenue"].isna().any():
        raise ValueError("Valid sales rows contain missing or non-numeric revenue.")
    return frame


def available_levels(data: pd.DataFrame) -> Dict[str, str]:
    """Return geographic levels that can be grouped, mapped to source column names."""
    return {level: column for level, choices in LEVEL_COLUMNS.items() if (column := next((c for c in choices if c in data.columns), None))}


def geography_metrics(data: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Return one summary per available city/state/country level.

    Revenue is summed from valid sales rows, orders count distinct order IDs,
    customers count distinct customer IDs when present, and AOV is revenue / orders.
    Missing region labels are retained as ``Unknown / missing``.
    """
    frame = _valid_sales(data)
    levels = available_levels(frame)
    if not levels:
        raise ValueError("Geography analysis requires at least one city, state, or country column.")
    customer_col = next((c for c in ("customer_id", "customerid", "client_id") if c in frame.columns), None)
    results = {}
    for level, column in levels.items():
        region = frame[column].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
        frame["_region"] = region.mask(region.isna() | region.eq(""), "Unknown / missing")
        grouped = frame.groupby("_region", dropna=False, sort=False)
        summary = grouped.agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"))
        if customer_col:
            summary["customers"] = grouped[customer_col].nunique(dropna=True)
        else:
            summary["customers"] = pd.NA
        summary["aov"] = summary["revenue"].div(summary["orders"].where(summary["orders"].ne(0)))
        summary = summary.rename_axis(level).reset_index()
        results[level] = summary.sort_values(["revenue", level], ascending=[False, True], kind="stable").reset_index(drop=True)
    return results


def top_bottom_regions(data: pd.DataFrame, level: str, n: int = 10) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Return top and bottom ``n`` regions by revenue at a geographic level."""
    if n < 1:
        raise ValueError("n must be at least 1.")
    metrics = geography_metrics(data)
    if level not in metrics:
        raise ValueError(f"Geographic level {level!r} is unavailable; found {list(metrics)}.")
    table = metrics[level]
    # Exclude unknown geography from ranked regions.
    table = table.loc[table[level].ne("Unknown / missing")]
    return table.head(n).reset_index(drop=True), table.sort_values(["revenue", level], ascending=[True, True], kind="stable").head(n).reset_index(drop=True)


def geography_bar_chart(summary: pd.DataFrame, level: str, n: int = 10) -> go.Figure:
    """Create a horizontal revenue chart for the top ``n`` regions."""
    if level not in summary.columns or "revenue" not in summary.columns:
        raise ValueError(f"Summary must contain {level!r} and 'revenue' columns.")
    ordered = summary.head(n).sort_values("revenue", ascending=True)
    details = ordered[[c for c in ("orders", "customers", "aov") if c in ordered.columns]]
    fig = go.Figure(go.Bar(
        x=ordered["revenue"], y=ordered[level], orientation="h", customdata=details,
        hovertemplate="%{y}<br>Revenue: %{x:,.2f}<br>Orders: %{customdata[0]}<br>Customers: %{customdata[1]}<br>AOV: %{customdata[2]:,.2f}<extra></extra>",
        marker_color="#2563eb", name="Revenue",
    ))
    fig.update_layout(title=f"Top {min(n, len(summary))} {level} regions by revenue", xaxis_title="Revenue", yaxis_title=level.title(), yaxis={"categoryorder": "total ascending"})
    return fig


def geography_choropleth(data: pd.DataFrame, level: str = "country") -> Optional[go.Figure]:
    """Create a Plotly choropleth when usable ISO country or US state codes exist.

    Country mapping expects ISO-3 codes. State mapping uses US postal codes and
    is available when the source has a state column and a state-code column.
    Returns ``None`` when the required code fields are absent or empty.
    """
    if level not in {"country", "state"}:
        return None
    frame = _valid_sales(data)
    region_col = available_levels(frame).get(level)
    code_col = next((c for c in CODE_COLUMNS[level] if c in frame.columns), None)
    if region_col is None or code_col is None:
        return None
    frame["_code"] = frame[code_col].astype("string").str.strip().str.upper()
    frame = frame.loc[frame["_code"].notna() & frame["_code"].ne("")]
    if frame.empty:
        return None
    agg = frame.groupby("_code", as_index=False).agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"))
    if level == "country":
        fig = px.choropleth(agg, locations="_code", locationmode="ISO-3", color="revenue", hover_name="_code", hover_data={"orders": True, "_code": False}, title="Revenue by country")
    else:
        if "country" in frame.columns:
            is_us = frame["country"].astype("string").str.strip().str.casefold().isin({"us", "usa", "united states", "united states of america"})
            frame = frame.loc[is_us]
        if frame.empty:
            return None
        agg = frame.groupby("_code", as_index=False).agg(revenue=("revenue", "sum"), orders=("order_id", "nunique"))
        if not agg["_code"].str.fullmatch(r"[A-Z]{2}").all():
            return None
        fig = px.choropleth(agg, locations="_code", locationmode="USA-states", color="revenue", hover_name="_code", hover_data={"orders": True, "_code": False}, scope="usa", title="Revenue by US state")
    return fig


def geography_insights(metrics: Dict[str, pd.DataFrame]) -> List[str]:
    """Generate three concise findings from the available geographic summaries."""
    if not metrics:
        raise ValueError("No geographic summaries are available.")
    usable = {level: table.loc[table[level].ne("Unknown / missing")] for level, table in metrics.items()}
    city_or_state = next((usable[level] for level in ("city", "state", "country") if level in usable and not usable[level].empty), None)
    primary_level = next((level for level in ("city", "state", "country") if level in usable and not usable[level].empty), None)
    if city_or_state is None:
        raise ValueError("No labeled regions are available for insights.")
    top = city_or_state.iloc[0]
    total = float(city_or_state["revenue"].sum())
    share = float(top["revenue"] / total * 100) if total else 0.0
    findings = [f"{top[primary_level]} leads {primary_level} revenue with {top['revenue']:,.2f} ({share:.1f}% of labeled {primary_level} revenue)."]
    for level in ("state", "country", "city"):
        table = usable.get(level)
        if table is not None and not table.empty:
            ranked = table.sort_values(["revenue", level], ascending=[True, True], kind="stable")
            low, high = ranked.iloc[0], ranked.iloc[-1]
            findings.append(f"{high[level]} has the highest {level} AOV ({high['aov']:,.2f}); {low[level]} has the lowest ({low['aov']:,.2f}).")
            break
    if len(findings) < 2:
        findings.append(f"The dataset contains {len(city_or_state)} labeled {primary_level} regions.")
    orders = int(city_or_state["orders"].sum())
    customers = int(city_or_state["customers"].sum()) if city_or_state["customers"].notna().any() else None
    customer_note = f" across {customers:,} region-customer memberships" if customers is not None else ""
    findings.append(f"The {primary_level} view covers {orders:,} orders{customer_note}; region-level customer counts can overlap when customers buy in multiple regions.")
    return findings[:3]


def build_geography_charts(data: pd.DataFrame, n: int = 10) -> Dict[str, go.Figure]:
    """Build a revenue bar chart per available level and any supported map."""
    metrics = geography_metrics(data)
    charts = {f"{level}_revenue": geography_bar_chart(summary, level, n=n) for level, summary in metrics.items()}
    map_level = "country" if "country" in metrics else "state"
    map_figure = geography_choropleth(data, map_level)
    if map_figure is not None:
        charts[f"{map_level}_choropleth"] = map_figure
    return charts


def analyze_geography(data: pd.DataFrame, n: int = 10) -> Dict[str, object]:
    """Return geography summaries, top/bottom tables, charts, and three insights."""
    metrics = geography_metrics(data)
    rankings = {level: top_bottom_regions(data, level, n=n) for level in metrics}
    charts = build_geography_charts(data, n=n)
    return {
        "metrics": metrics,
        "top_regions": {level: pair[0] for level, pair in rankings.items()},
        "bottom_regions": {level: pair[1] for level, pair in rankings.items()},
        "charts": charts,
        "insights": geography_insights(metrics),
    }
