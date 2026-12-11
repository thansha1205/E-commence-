"""Discount bucket comparisons and category effects."""

from typing import Dict, List, Optional

import pandas as pd
import plotly.graph_objects as go


BUCKETS = ["None", "Low", "Medium", "High"]
DISCOUNT_COLUMNS = ("discount", "discount_rate", "discount_pct", "discount_percent", "discount_percentage")
LIST_PRICE_COLUMNS = ("list_price", "original_price", "regular_price", "mrp", "retail_price", "unit_list_price")
PAID_PRICE_COLUMNS = ("paid_price", "sale_price", "net_unit_price", "selling_price")
QUANTITY_COLUMNS = ("quantity", "qty", "units")
CATEGORY_COLUMNS = ("category", "product_category", "category_name")
INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}


def _column(data: pd.DataFrame, names: tuple) -> Optional[str]:
    return next((name for name in names if name in data.columns), None)


def _valid_rows(data: pd.DataFrame) -> pd.DataFrame:
    required = {"order_id", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required discount columns: {sorted(missing)}")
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
    if frame["order_id"].isna().any() or frame["revenue"].isna().any():
        raise ValueError("Valid discount rows must have order IDs and numeric revenue.")
    quantity_col = _column(frame, QUANTITY_COLUMNS)
    if quantity_col is None:
        raise ValueError("Discount analysis requires quantity/units to compare units sold.")
    frame["_units"] = pd.to_numeric(frame[quantity_col], errors="coerce")
    if frame["_units"].isna().any():
        raise ValueError("Valid discount rows contain missing or non-numeric quantity.")

    explicit_col = _column(frame, DISCOUNT_COLUMNS)
    if explicit_col:
        rate = pd.to_numeric(frame[explicit_col], errors="coerce")
        # Project cleaning conventions allow fractions (0–1) and percentages (1–100).
        rate = rate.where(rate <= 1, rate / 100)
        frame["_discount_rate"] = rate.where(rate.between(0, 1))
        method = f"Discount derived from `{explicit_col}`; values over 1 are treated as percentages and values from 0 to 1 as fractions."
    else:
        list_col = _column(frame, LIST_PRICE_COLUMNS)
        paid_col = _column(frame, PAID_PRICE_COLUMNS)
        if list_col is None:
            raise ValueError("No discount column or list-price column is available to derive discount rates.")
        list_price = pd.to_numeric(frame[list_col], errors="coerce")
        if paid_col:
            paid_price = pd.to_numeric(frame[paid_col], errors="coerce")
            price_assumption = f"`{paid_col}` is the paid unit price"
        elif frame["_units"].ne(0).all():
            paid_price = frame["revenue"].div(frame["_units"])
            price_assumption = "paid unit price is `revenue / quantity`"
        elif "unit_price" in frame.columns:
            paid_price = pd.to_numeric(frame["unit_price"], errors="coerce")
            price_assumption = "`unit_price` is the paid unit price"
        else:
            raise ValueError("Cannot derive paid unit price from revenue because quantity contains zero values.")
        frame["_discount_rate"] = ((list_price - paid_price) / list_price).where(list_price.gt(0)).where(lambda values: values.between(0, 1))
        method = f"Discount derived as (list price `{list_col}` − {price_assumption}) / list price. This assumes revenue reflects the paid merchandise price and excludes any extra fees or tax."
    frame["_discount_bucket"] = pd.cut(
        frame["_discount_rate"], bins=[-0.0000001, 0, 0.10, 0.25, 1.0],
        labels=BUCKETS, include_lowest=True, right=True,
    ).astype("string")
    frame["_discount_bucket"] = frame["_discount_bucket"].fillna("Unknown")
    frame.attrs["discount_assumption"] = method
    return frame


def _bucket_order_table(frame: pd.DataFrame) -> pd.DataFrame:
    """Assign each order to its quantity-weighted average discount bucket."""
    weighted = frame.assign(_discount_weight=frame["_discount_rate"].fillna(0) * frame["_units"].abs())
    orders = weighted.groupby("order_id", as_index=False, sort=False).agg(
        units=("_units", "sum"), revenue=("revenue", "sum"),
        discount_weight=("_discount_weight", "sum"), weight_units=("_units", lambda values: values.abs().sum()),
        bucket_known=("_discount_rate", "count"), lines=("_discount_rate", "size"),
    )
    orders["average_discount_rate"] = orders["discount_weight"].div(orders["weight_units"].where(orders["weight_units"].ne(0)))
    # If any line lacks a discount rate, avoid presenting the partial mean as a whole-order rate.
    orders.loc[orders["bucket_known"].ne(orders["lines"]), "average_discount_rate"] = pd.NA
    orders["discount_bucket"] = pd.cut(orders["average_discount_rate"], bins=[-0.0000001, 0, .10, .25, 1], labels=BUCKETS, include_lowest=True, right=True).astype("string").fillna("Unknown")
    return orders


def _summary(rows: pd.DataFrame, group: str = "_discount_bucket", bucket_name: str = "discount_bucket") -> pd.DataFrame:
    result = rows.groupby(group, observed=False, dropna=False).agg(
        units=("_units", "sum") if "_units" in rows.columns else ("units", "sum"),
        revenue=("revenue", "sum"), orders=("order_id", "nunique"),
    ).reset_index().rename(columns={group: bucket_name})
    result["aov"] = result["revenue"].div(result["orders"].where(result["orders"].ne(0))).fillna(0.0)
    return result


def discount_metrics(data: pd.DataFrame) -> pd.DataFrame:
    """Compare units, revenue, distinct orders, AOV, and discount by order bucket."""
    frame = _valid_rows(data)
    orders = _bucket_order_table(frame)
    summary = orders.groupby("discount_bucket", observed=False).agg(
        units=("units", "sum"), revenue=("revenue", "sum"), orders=("order_id", "nunique"),
        average_discount_pct=("average_discount_rate", "mean"),
    ).reindex(BUCKETS + ["Unknown"], fill_value=0).rename_axis("discount_bucket").reset_index()
    summary["aov"] = summary["revenue"].div(summary["orders"].where(summary["orders"].ne(0))).fillna(0.0)
    total_revenue = summary["revenue"].sum()
    summary["revenue_share"] = summary["revenue"].div(total_revenue).fillna(0.0) if total_revenue else 0.0
    return summary


def discount_by_category(data: pd.DataFrame) -> pd.DataFrame:
    """Return units, revenue, orders, AOV, and discount bucket within category."""
    frame = _valid_rows(data)
    category_col = _column(frame, CATEGORY_COLUMNS)
    if category_col is None:
        raise ValueError("Discount by category requires a category field.")
    frame["_category"] = frame[category_col].astype("string").str.strip().replace("", pd.NA).fillna("Unknown / missing")
    result = frame.groupby(["_category", "_discount_bucket"], observed=False, dropna=False).agg(
        units=("_units", "sum"), revenue=("revenue", "sum"), orders=("order_id", "nunique"),
        average_discount_pct=("_discount_rate", "mean"),
    ).reset_index().rename(columns={"_category": "category", "_discount_bucket": "discount_bucket"})
    result["aov"] = result["revenue"].div(result["orders"].where(result["orders"].ne(0))).fillna(0.0)
    return result.sort_values(["category", "discount_bucket"], kind="stable").reset_index(drop=True)


def discount_assumption(data: pd.DataFrame) -> str:
    """Describe whether discount is explicit or inferred from prices."""
    _valid_rows(data)
    return str(_valid_rows(data).attrs.get("discount_assumption", "Discount assumption unavailable."))


def discount_chart(summary: pd.DataFrame) -> go.Figure:
    """Create a bar chart comparing total revenue by order discount bucket."""
    fig = go.Figure(go.Bar(
        x=summary["discount_bucket"], y=summary["revenue"], customdata=summary[["orders", "units", "aov", "revenue_share"]],
        marker_color=["#2563eb", "#0f766e", "#f59e0b", "#ef4444", "#64748b"][:len(summary)],
        hovertemplate="%{x}<br>Revenue: %{y:,.2f}<br>Orders: %{customdata[0]}<br>Units: %{customdata[1]:,.0f}<br>AOV: %{customdata[2]:,.2f}<br>Revenue share: %{customdata[3]:.1%}<extra></extra>",
    ))
    fig.update_layout(title="Revenue by order discount level", xaxis_title="Discount level", yaxis_title="Revenue")
    return fig


def category_discount_chart(by_category: pd.DataFrame) -> go.Figure:
    """Create grouped revenue bars by discount bucket for each category."""
    fig = go.Figure()
    for bucket in BUCKETS:
        rows = by_category.loc[by_category["discount_bucket"].eq(bucket)]
        fig.add_bar(x=rows["category"], y=rows["revenue"], name=bucket, customdata=rows[["orders", "aov"]],
                    hovertemplate="%{x}<br>" + bucket + "<br>Revenue: %{y:,.2f}<br>Orders: %{customdata[0]}<br>AOV: %{customdata[1]:,.2f}<extra></extra>")
    fig.update_layout(title="Discount effect by category", xaxis_title="Category", yaxis_title="Revenue", barmode="group")
    return fig


def discount_insights(summary: pd.DataFrame, by_category: pd.DataFrame, assumption: str) -> List[str]:
    """Return three findings, including the observed revenue/discount comparison."""
    known = summary.loc[summary["discount_bucket"].isin(BUCKETS) & summary["orders"].gt(0)]
    if known.empty:
        raise ValueError("No orders with an identifiable discount bucket are available for insights.")
    lead = known.sort_values(["revenue", "discount_bucket"], ascending=[False, True], kind="stable").iloc[0]
    findings = [f"{lead['discount_bucket']} discounts contributed the most revenue ({lead['revenue']:,.2f}, {lead['revenue_share']:.1%} of total) across {int(lead['orders']):,} orders."]
    none = summary.loc[summary["discount_bucket"].eq("None")]
    high = summary.loc[summary["discount_bucket"].eq("High")]
    if not none.empty and not high.empty and none.iloc[0]["orders"] and high.iloc[0]["orders"]:
        no_discount_rev, high_discount_rev = float(none.iloc[0]["revenue"]), float(high.iloc[0]["revenue"])
        delta = (high_discount_rev / no_discount_rev - 1) * 100 if no_discount_rev else None
        comparison = (f"High-discount orders generated {high_discount_rev:,.2f} total revenue versus {no_discount_rev:,.2f} with no discount ({delta:+.1f}% observed difference)." if delta is not None else f"High-discount orders generated {high_discount_rev:,.2f}; the no-discount group had zero revenue for comparison.")
        findings.append(comparison + " This is an observational comparison and does not show that deeper discounts caused the revenue difference.")
    else:
        findings.append("A high-discount versus no-discount revenue comparison is unavailable because one of those groups has no orders.")
    if not by_category.empty:
        category_totals = by_category.groupby("category")["revenue"].sum().sort_values(ascending=False)
        findings.append(f"{category_totals.index[0]} generated the most revenue across discount levels ({category_totals.iloc[0]:,.2f}).")
    else:
        findings.append(assumption)
    return findings


def analyze_discounts(data: pd.DataFrame) -> Dict[str, object]:
    """Build order-level and category-level discount results, charts, and insights."""
    frame = _valid_rows(data)
    summary = discount_metrics(data)
    category_col = _column(frame, CATEGORY_COLUMNS)
    by_category = discount_by_category(data) if category_col else pd.DataFrame()
    assumption = str(frame.attrs.get("discount_assumption", "Discount assumption unavailable."))
    return {"summary": summary, "by_category": by_category, "assumption": assumption,
            "chart": discount_chart(summary),
            "category_chart": category_discount_chart(by_category) if not by_category.empty else None,
            "insights": discount_insights(summary, by_category, assumption)}
