"""Product/category revenue rankings, Pareto analysis, Plotly charts, and insights."""

from typing import Dict, List, Tuple

import pandas as pd
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
UNKNOWN_CATEGORY = "Unknown / missing"
UNKNOWN_PRODUCT = "Unknown product"
UNKNOWN_CATEGORY_VALUES = {"", "unknown", "n/a", "na", "none", "null", "unspecified", "not available"}


def _valid_sales(data: pd.DataFrame) -> pd.DataFrame:
    """Return valid, numerically complete sales rows for product analysis."""
    required = {"order_id", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required sales columns: {sorted(missing)}")
    if "is_valid_order" in data.columns:
        values = data["is_valid_order"]
        if pd.api.types.is_bool_dtype(values):
            mask = values.fillna(False)
        else:
            mask = values.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
        frame = data.loc[mask].copy()
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        frame = data.loc[status.notna() & ~status.isin(INVALID_ORDER_STATUSES)].copy()
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")

    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    if frame["order_id"].isna().any():
        raise ValueError("Valid sales rows contain missing order_id values; inspect the cleaner quarantine output.")
    if frame["revenue"].isna().any():
        raise ValueError("Valid sales rows contain missing/non-numeric revenue; resolve or explicitly exclude these rows before ranking.")
    return frame


def _column(frame: pd.DataFrame, candidates: Tuple[str, ...], label: str) -> str:
    """Find an available column from canonical and common source names."""
    for candidate in candidates:
        if candidate in frame.columns:
            return candidate
    raise ValueError(f"Could not identify {label} column; expected one of {candidates}.")


def _product_aggregates(data: pd.DataFrame) -> pd.DataFrame:
    frame = _valid_sales(data)
    product_id = next((c for c in ("product_id", "sku", "item_id") if c in frame.columns), None)
    product_name = next((c for c in ("product_name", "product", "item_name") if c in frame.columns), None)
    if product_id is None and product_name is None:
        raise ValueError("Product analysis requires a product_id or product_name column.")
    if "quantity" not in frame.columns:
        raise ValueError("Product analysis requires a quantity column to report units sold.")
    frame["quantity"] = pd.to_numeric(frame["quantity"], errors="coerce")
    if frame["quantity"].isna().any():
        raise ValueError("Valid sales rows contain missing/non-numeric quantity; units sold would be understated.")

    if product_id:
        frame["_product_key"] = frame[product_id].astype("string").str.strip()
        frame["_product_key"] = frame["_product_key"].mask(frame["_product_key"].eq(""), pd.NA).fillna(UNKNOWN_PRODUCT)
    else:
        frame["_product_key"] = frame[product_name].astype("string").str.strip()
        frame["_product_key"] = frame["_product_key"].mask(frame["_product_key"].eq(""), pd.NA).fillna(UNKNOWN_PRODUCT)

    grouped = frame.groupby("_product_key", dropna=False, sort=False)
    result = grouped.agg(
        revenue=("revenue", "sum"),
        orders=("order_id", "nunique"),
        units=("quantity", "sum"),
    )
    if product_id:
        result = result.rename_axis("product_id").reset_index()
        if product_name:
            names = grouped[product_name].agg(lambda values: values.dropna().astype(str).iloc[0] if values.notna().any() else UNKNOWN_PRODUCT)
            result["product_name"] = result["product_id"].map(names)
            result["product_label"] = result["product_name"].where(result["product_name"].ne(UNKNOWN_PRODUCT), result["product_id"])
        else:
            result["product_name"] = result["product_id"]
            result["product_label"] = result["product_id"]
    else:
        result = result.rename_axis("product_name").reset_index()
        result["product_id"] = result["product_name"]
        result["product_label"] = result["product_name"]
    return result.sort_values(["revenue", "product_id"], ascending=[False, True], kind="stable").reset_index(drop=True)


def top_products_by_revenue(data: pd.DataFrame, n: int = 10) -> pd.DataFrame:
    """Return the top ``n`` products by valid-order revenue, with orders and units."""
    if n < 1:
        raise ValueError("n must be at least 1.")
    return _product_aggregates(data).head(n)


def categories_by_revenue(data: pd.DataFrame) -> pd.DataFrame:
    """Return category revenue and percent share of total valid-order revenue.

    Null, blank, or recognized unknown labels are grouped under
    ``Unknown / missing``. This bucket remains in the denominator and results.
    """
    frame = _valid_sales(data)
    category_col = _column(frame, ("category", "product_category", "category_name"), "category")
    category = frame[category_col].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
    is_unknown = category.isna() | category.str.casefold().isin(UNKNOWN_CATEGORY_VALUES)
    category = category.str.title().mask(is_unknown, UNKNOWN_CATEGORY)
    frame["_category"] = category
    result = frame.groupby("_category", dropna=False, as_index=False).agg(revenue=("revenue", "sum"))
    result = result.rename(columns={"_category": "category"})
    total = float(frame["revenue"].sum())
    result["revenue_share_pct"] = result["revenue"].div(total).mul(100) if total != 0 else pd.NA
    return result.sort_values("revenue", ascending=False, kind="stable").reset_index(drop=True)


def pareto_products(data: pd.DataFrame, target_share: float = 0.80) -> pd.DataFrame:
    """Return products ranked with cumulative revenue and cumulative share."""
    if not 0 < target_share <= 1:
        raise ValueError("target_share must be greater than 0 and at most 1.")
    products = _product_aggregates(data)
    total = float(products["revenue"].sum())
    if total <= 0:
        raise ValueError("Pareto analysis requires positive total valid-order revenue.")
    products["cumulative_revenue"] = products["revenue"].cumsum()
    products["cumulative_revenue_share"] = products["cumulative_revenue"] / total
    products["reaches_target"] = products["cumulative_revenue_share"] >= target_share
    products["target_share"] = target_share
    return products


def pareto_summary(data: pd.DataFrame, target_share: float = 0.80) -> Dict[str, float | int]:
    """Summarize the count and catalog share needed to reach a revenue target."""
    pareto = pareto_products(data, target_share)
    qualifying_count = int(pareto["reaches_target"].idxmax()) + 1 if pareto["reaches_target"].any() else len(pareto)
    product_count = len(pareto)
    return {
        "target_revenue_share_pct": target_share * 100,
        "products_to_target": qualifying_count,
        "total_products": product_count,
        "product_share_pct": qualifying_count / product_count * 100 if product_count else 0.0,
        "revenue_share_at_cutoff_pct": float(pareto.loc[qualifying_count - 1, "cumulative_revenue_share"] * 100) if qualifying_count else 0.0,
    }


def product_insights(data: pd.DataFrame, target_share: float = 0.80) -> List[str]:
    """Generate three plain-English findings from the provided sales data."""
    products = _product_aggregates(data)
    if products.empty:
        raise ValueError("No valid sales rows are available for product insights.")
    categories = categories_by_revenue(data)
    pareto = pareto_summary(data, target_share)
    total_revenue = float(products["revenue"].sum())
    top = products.iloc[0]
    top_share = float(top["revenue"] / total_revenue * 100) if total_revenue else 0.0
    leading_category = categories.iloc[0]
    if pd.isna(leading_category["revenue_share_pct"]):
        category_text = "Category revenue shares are undefined because total revenue is zero."
    else:
        category_text = (
            f"{leading_category['category']} is the largest category, contributing "
            f"{leading_category['revenue_share_pct']:.1f}% of valid-order revenue."
        )
    return [
        f"{top['product_label']} is the top product at {top_share:.1f}% of valid-order revenue ({top['revenue']:,.2f}).",
        category_text,
        f"{pareto['products_to_target']} of {pareto['total_products']} products ({pareto['product_share_pct']:.1f}%) account for at least {target_share:.0%} of revenue.",
    ]


def top_products_chart(products: pd.DataFrame) -> go.Figure:
    """Create a horizontal bar chart for top products by revenue."""
    ordered = products.sort_values("revenue", ascending=True)
    fig = go.Figure(go.Bar(
        x=ordered["revenue"], y=ordered["product_label"], orientation="h",
        customdata=ordered[["orders", "units"]],
        hovertemplate="%{y}<br>Revenue: %{x:,.2f}<br>Orders: %{customdata[0]}<br>Units: %{customdata[1]}<extra></extra>",
        marker_color="#2563eb", name="Revenue",
    ))
    fig.update_layout(title="Top products by revenue", xaxis_title="Revenue", yaxis_title="Product", yaxis={"categoryorder": "total ascending"})
    return fig


def top_categories_chart(categories: pd.DataFrame) -> go.Figure:
    """Create a horizontal category revenue chart with share in hover details."""
    ordered = categories.sort_values("revenue", ascending=True)
    fig = go.Figure(go.Bar(
        x=ordered["revenue"], y=ordered["category"], orientation="h",
        customdata=ordered[["revenue_share_pct"]],
        hovertemplate="%{y}<br>Revenue: %{x:,.2f}<br>Share: %{customdata[0]:.1f}%<extra></extra>",
        marker_color="#0f766e", name="Revenue",
    ))
    fig.update_layout(title="Category revenue", xaxis_title="Revenue", yaxis_title="Category", yaxis={"categoryorder": "total ascending"})
    return fig


def category_share_chart(categories: pd.DataFrame) -> go.Figure:
    """Create a donut chart of category share, including the unknown bucket."""
    fig = go.Figure(go.Pie(
        labels=categories["category"], values=categories["revenue"], hole=0.45,
        customdata=categories["revenue_share_pct"],
        hovertemplate="%{label}<br>Revenue: %{value:,.2f}<br>Share: %{customdata:.1f}%<extra></extra>",
        sort=False,
    ))
    fig.update_layout(title="Share of total revenue by category")
    return fig


def pareto_chart(data: pd.DataFrame, target_share: float = 0.80) -> go.Figure:
    """Create a Pareto chart of product revenue and cumulative revenue share."""
    pareto = pareto_products(data, target_share)
    labels = pareto["product_label"].astype(str).tolist()
    fig = go.Figure()
    fig.add_trace(go.Bar(x=labels, y=pareto["revenue"], name="Revenue", marker_color="#2563eb"))
    fig.add_trace(go.Scatter(
        x=labels, y=pareto["cumulative_revenue_share"] * 100, name="Cumulative revenue share",
        mode="lines+markers", yaxis="y2", line={"color": "#f97316", "width": 3},
        hovertemplate="%{x}<br>Cumulative share: %{y:.1f}%<extra></extra>",
    ))
    if labels:
        fig.add_trace(go.Scatter(
            x=[labels[0], labels[-1]], y=[target_share * 100, target_share * 100],
            mode="lines", yaxis="y2", name=f"{target_share:.0%} target",
            line={"color": "#64748b", "dash": "dash"}, hoverinfo="skip",
        ))
    fig.update_layout(
        title="Product revenue Pareto analysis", xaxis_title="Products ranked by revenue",
        yaxis={"title": "Revenue"}, yaxis2={"title": "Cumulative revenue share", "overlaying": "y", "side": "right", "range": [0, 100], "ticksuffix": "%"},
    )
    return fig


def build_product_charts(data: pd.DataFrame, n: int = 10) -> Dict[str, go.Figure]:
    """Build top-product, category-revenue, and category-share charts."""
    products = top_products_by_revenue(data, n=n)
    categories = categories_by_revenue(data)
    return {
        "top_products": top_products_chart(products),
        "top_categories": top_categories_chart(categories),
        "category_share": category_share_chart(categories),
        "pareto": pareto_chart(data),
    }
