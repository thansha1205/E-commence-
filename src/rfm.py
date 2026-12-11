"""RFM scoring, customer segments, segment summaries, and marketing guidance."""

from datetime import date, datetime, timedelta
from typing import Dict, List, Union

import pandas as pd
import plotly.graph_objects as go


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
SEGMENT_ORDER = ["Champions", "Loyal", "Potential Loyalist", "New", "At Risk", "Hibernating", "Lost"]

# Segment rules (evaluated from top to bottom; first matching rule wins):
# | Segment             | Rule                                                   |
# |---------------------|--------------------------------------------------------|
# | Champions           | R >= 4, F >= 4, M >= 4                                 |
# | Loyal               | F >= 4 and R >= 3                                      |
# | Potential Loyalist  | R >= 4 and F in {2, 3}                                 |
# | New                 | R = 5 and F = 1                                        |
# | At Risk             | R <= 2 and F >= 3                                      |
# | Hibernating         | R <= 2 and F <= 2 and M >= 2                           |
# | Lost                | All remaining score combinations                      |
SEGMENT_RULES = [
    ("Champions", lambda r, f, m: r >= 4 and f >= 4 and m >= 4),
    ("Loyal", lambda r, f, m: f >= 4 and r >= 3),
    ("Potential Loyalist", lambda r, f, m: r >= 4 and f in {2, 3}),
    ("New", lambda r, f, m: r == 5 and f == 1),
    ("At Risk", lambda r, f, m: r <= 2 and f >= 3),
    ("Hibernating", lambda r, f, m: r <= 2 and f <= 2 and m >= 2),
    ("Lost", lambda r, f, m: True),
]

MARKETING_SUGGESTIONS = {
    "Champions": "Reward advocacy with early access, VIP benefits, and referral recognition.",
    "Loyal": "Protect the relationship with loyalty rewards and relevant cross-sell offers.",
    "Potential Loyalist": "Encourage a second or third purchase with onboarding and personalized recommendations.",
    "New": "Welcome the customer and guide them toward a useful next purchase.",
    "At Risk": "Win back valuable customers with tailored outreach and a clear reason to return.",
    "Hibernating": "Use a low-friction reactivation message and a relevant reminder of prior value.",
    "Lost": "Test a modest win-back offer, and suppress contacts that remain unresponsive.",
}


def get_reference_date(max_order_date: Union[date, datetime, pd.Timestamp]) -> date:
    """Return the day after the maximum order date."""
    return max_order_date.date() + timedelta(days=1) if isinstance(max_order_date, (datetime, pd.Timestamp)) else max_order_date + timedelta(days=1)


def _valid_orders(data: pd.DataFrame) -> pd.DataFrame:
    required = {"order_id", "customer_id", "revenue"}
    missing = required.difference(data.columns)
    if missing:
        raise ValueError(f"DataFrame is missing required RFM columns: {sorted(missing)}")
    date_col = next((column for column in ("order_date", "date", "order_timestamp") if column in data.columns), None)
    if date_col is None:
        raise ValueError("RFM analysis requires an order date column.")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask & data["customer_id"].notna() & data["order_id"].notna()].copy()
    frame["_order_date"] = pd.to_datetime(frame[date_col], errors="coerce")
    frame["revenue"] = pd.to_numeric(frame["revenue"], errors="coerce")
    frame = frame.loc[frame["_order_date"].notna()]
    if frame["revenue"].isna().any():
        raise ValueError("Valid dated orders contain missing or non-numeric revenue.")
    return frame


def score_rfm(rfm: pd.DataFrame) -> pd.DataFrame:
    """Assign 1–5 quantile scores; rank(method='first') makes tied values deterministic.

    For Recency, lower days score higher. Frequency and Monetary score higher
    when their values are higher. Customer ID order is used as a stable tie
    breaker when equal metric values occur.
    """
    required = {"recency", "frequency", "monetary"}
    missing = required.difference(rfm.columns)
    if missing:
        raise ValueError(f"RFM table is missing score columns: {sorted(missing)}")
    scored = rfm.copy()
    stable_index = scored["customer_id"].astype("string") if "customer_id" in scored.columns else scored.index.to_series().astype("string")
    tie_order = stable_index.rank(method="first").astype(int)
    row_order = tie_order.sort_values(kind="stable").index
    for metric, ascending in (("recency", False), ("frequency", True), ("monetary", True)):
        order = scored.loc[row_order, metric].rank(method="first", ascending=ascending)
        # Rank maps distinct/tied observations onto 1..5 quantile bands.
        quantile_score = ((order - 1) * 5 / len(scored)).apply(lambda value: int(value // 1) + 1).clip(1, 5).astype(int)
        scored.loc[row_order, f"{metric[0]}_score"] = quantile_score.to_numpy()
    for col in ("r_score", "f_score", "m_score"):
        scored[col] = scored[col].astype(int)
    scored["rfm_score"] = scored[["r_score", "f_score", "m_score"]].astype(str).agg("".join, axis=1)
    scored["segment"] = [
        next(name for name, rule in SEGMENT_RULES if rule(int(r), int(f), int(m)))
        for r, f, m in zip(scored["r_score"], scored["f_score"], scored["m_score"])
    ]
    return scored


def calculate_rfm(data: pd.DataFrame, reference_date: Union[date, datetime, pd.Timestamp, None] = None) -> pd.DataFrame:
    """Compute customer Recency, Frequency, Monetary, scores, and segment.

    Recency is calendar days since the customer's last valid order. Frequency
    counts distinct orders, and Monetary sums valid row revenue. When omitted,
    the reference date is one day after the maximum valid order date.
    """
    frame = _valid_orders(data)
    if frame.empty:
        return pd.DataFrame(columns=["customer_id", "recency", "frequency", "monetary", "r_score", "f_score", "m_score", "rfm_score", "segment"])
    max_date = frame["_order_date"].max()
    ref = pd.Timestamp(reference_date or get_reference_date(max_date)).normalize()
    orders = frame.groupby(["customer_id", "order_id"], as_index=False).agg(order_date=("_order_date", "min"), revenue=("revenue", "sum"))
    metrics = orders.groupby("customer_id", as_index=False).agg(last_order_date=("order_date", "max"), frequency=("order_id", "nunique"), monetary=("revenue", "sum"))
    metrics["recency"] = (ref - metrics["last_order_date"].dt.normalize()).dt.days
    return score_rfm(metrics[["customer_id", "recency", "frequency", "monetary", "last_order_date"]])


def segment_summary(rfm: pd.DataFrame) -> pd.DataFrame:
    """Return customer count, revenue share, and mean R/F/M by segment."""
    if rfm.empty:
        return pd.DataFrame(columns=["segment", "customers", "monetary", "revenue_share", "average_recency", "average_frequency", "average_monetary", "marketing_suggestion"])
    summary = rfm.groupby("segment", as_index=False).agg(
        customers=("customer_id", "nunique"), monetary=("monetary", "sum"),
        average_recency=("recency", "mean"), average_frequency=("frequency", "mean"), average_monetary=("monetary", "mean"),
    )
    summary = summary.set_index("segment").reindex(SEGMENT_ORDER, fill_value=0).rename_axis("segment").reset_index()
    for column in ("customers", "monetary", "average_recency", "average_frequency", "average_monetary"):
        summary[column] = summary[column].fillna(0)
    total_monetary = float(rfm["monetary"].sum())
    summary["revenue_share"] = summary["monetary"].div(total_monetary).fillna(0.0) if total_monetary else 0.0
    summary["marketing_suggestion"] = summary["segment"].map(MARKETING_SUGGESTIONS)
    summary["_order"] = summary["segment"].map({name: i for i, name in enumerate(SEGMENT_ORDER)})
    return summary.sort_values("_order").drop(columns="_order").reset_index(drop=True)


def segment_size_chart(summary: pd.DataFrame) -> go.Figure:
    """Create a customer count chart by RFM segment."""
    fig = go.Figure(go.Bar(x=summary["segment"], y=summary["customers"], marker_color="#2563eb", name="Customers"))
    fig.update_layout(title="Customer count by RFM segment", xaxis_title="Segment", yaxis_title="Customers")
    return fig


def segment_revenue_chart(summary: pd.DataFrame) -> go.Figure:
    """Create a revenue chart by RFM segment."""
    fig = go.Figure(go.Bar(x=summary["segment"], y=summary["monetary"], marker_color="#0f766e", name="Revenue"))
    fig.update_layout(title="Revenue by RFM segment", xaxis_title="Segment", yaxis_title="Revenue")
    return fig


def rfm_insights(rfm: pd.DataFrame, summary: pd.DataFrame) -> List[str]:
    """Return three concise customer-value and segment findings."""
    if rfm.empty:
        raise ValueError("No valid customer orders are available for RFM insights.")
    leader = summary.sort_values("monetary", ascending=False, kind="stable").iloc[0]
    largest = summary.sort_values("customers", ascending=False, kind="stable").iloc[0]
    at_risk = summary.loc[summary["segment"].isin(["At Risk", "Hibernating", "Lost"])]
    at_risk_customers = int(at_risk["customers"].sum())
    at_risk_share = at_risk_customers / len(rfm) if len(rfm) else 0.0
    return [
        f"{leader['segment']} contributes the most customer revenue ({leader['monetary']:,.2f}, {leader['revenue_share']:.1%} of total).",
        f"{largest['segment']} is the largest segment with {int(largest['customers']):,} customers ({largest['customers'] / len(rfm):.1%} of the customer base).",
        f"{at_risk_customers:,} customers ({at_risk_share:.1%}) are At Risk, Hibernating, or Lost; use the segment-specific suggestions to prioritize reactivation.",
    ]


def analyze_rfm(data: pd.DataFrame) -> Dict[str, object]:
    """Build customer-level RFM results, segment summaries, charts, and insights."""
    rfm = calculate_rfm(data)
    summary = segment_summary(rfm)
    return {"customers": rfm, "segments": summary,
            "segment_size_chart": segment_size_chart(summary),
            "segment_revenue_chart": segment_revenue_chart(summary),
            "insights": rfm_insights(rfm, summary) if not rfm.empty else []}
