"""Shared visual styling for the Streamlit dashboard pages."""

import plotly.graph_objects as go
import streamlit as st
from src.dashboard import load_dashboard_data


PALETTE = ["#2563EB", "#0F766E", "#F59E0B", "#DC4C64", "#7C3AED", "#0891B2", "#64748B"]


@st.cache_data(show_spinner="Loading sales data…")
def load_dashboard_cached():
    """Load and prepare source data once for all pages and reruns."""
    return load_dashboard_data()


def apply_theme() -> None:
    """Apply consistent page, heading, sidebar, and KPI styling."""
    st.markdown(
        """
        <style>
        :root { --brand-blue: #2563EB; --brand-teal: #0F766E; --ink: #172033; }
        .stApp { color: var(--ink); }
        [data-testid="stSidebar"] { background: #F4F7FB; }
        h1, h2, h3 { color: var(--ink); letter-spacing: -0.02em; }
        [data-testid="stMetric"] { background: #FFFFFF; border: 1px solid #E2E8F0;
            padding: 0.8rem 1rem; border-radius: 0.75rem; }
        [data-testid="stMetricLabel"] { color: #475569; }
        [data-testid="stMetricValue"] { color: var(--brand-blue); }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_chart(figure: go.Figure, area=None, key: str = None) -> None:
    """Apply common Plotly layout, separators, colors, and responsive rendering."""
    figure.update_layout(
        template="plotly_white",
        colorway=PALETTE,
        font={"family": "Arial, sans-serif", "size": 13, "color": "#172033"},
        title={"font": {"size": 18, "color": "#172033"}, "x": 0.02, "xanchor": "left"},
        margin={"l": 20, "r": 24, "t": 58, "b": 28},
        hoverlabel={"bgcolor": "white", "font": {"color": "#172033", "size": 13}},
        hovermode=figure.layout.hovermode or "closest",
    )
    for axis_name in ("xaxis", "yaxis", "yaxis2"):
        axis = getattr(figure.layout, axis_name, None)
        if axis is None:
            continue
        title = str(axis.title.text or "").casefold()
        if any(word in title for word in ("revenue", "clv", "aov", "value", "amount")):
            axis.tickformat = ",.2f"
        elif any(word in title for word in ("customers", "orders", "units", "days")):
            axis.tickformat = ",.0f"
        axis.showgrid = True
        axis.gridcolor = "#E8EDF4"
        axis.zerolinecolor = "#CBD5E1"
    target = area if area is not None else st
    target.plotly_chart(figure, use_container_width=True, config={"displaylogo": False, "responsive": True}, key=key)


def dataframe_config(dataframe):
    """Create consistent localized number formats based on column names."""
    config = {}
    for column in dataframe.columns:
        name = str(column).casefold()
        if any(token in name for token in ("revenue", "monetary", "clv", "aov", "amount", "price")):
            config[column] = st.column_config.NumberColumn(format="localized")
        elif name.endswith("_pct") or name.endswith("(%)"):
            # These project columns store percentage points (e.g. 12.5), not fractions.
            config[column] = st.column_config.NumberColumn(format="localized")
        elif "share" in name or "rate" in name or "confidence" in name or "support" in name:
            config[column] = st.column_config.NumberColumn(format="percent")
        elif any(token in name for token in ("orders", "customers", "units", "frequency")):
            config[column] = st.column_config.NumberColumn(format="localized")
    return config


def render_table(dataframe, area=None, **kwargs) -> None:
    """Render a table with consistent thousands separators and percentage fields."""
    target = area if area is not None else st
    kwargs.setdefault("use_container_width", True)
    kwargs.setdefault("hide_index", True)
    kwargs.setdefault("column_config", dataframe_config(dataframe))
    target.dataframe(dataframe, **kwargs)
