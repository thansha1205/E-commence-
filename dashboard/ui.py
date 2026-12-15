"""Shared light-blue & white styling, dataset upload, filters, and layout helpers."""

from io import BytesIO
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.clean_data import clean_table
from src.config import PROJECT_ROOT
from src.dashboard import filter_options, filter_sales, load_dashboard_data


PALETTE = [
    "#2563EB",  # Primary Blue
    "#0EA5E9",  # Sky Blue
    "#10B981",  # Emerald Green
    "#F59E0B",  # Amber
    "#EC4899",  # Pink
    "#6366F1",  # Indigo
]
UPLOAD_TYPES = ["csv", "tsv", "xlsx", "xls", "json", "parquet"]


@st.cache_data(show_spinner="Loading sales data…")
def load_dashboard_cached() -> pd.DataFrame:
    """Load and prepare source data once for all pages and reruns."""
    return load_dashboard_data()


def _load_uploaded_file(uploaded_file) -> pd.DataFrame:
    """Parse an uploaded file in memory and normalize it through clean_table when needed."""
    name = uploaded_file.name
    suffix = Path(name).suffix.lower()
    raw_bytes = uploaded_file.getvalue()
    buffer = BytesIO(raw_bytes)

    if suffix == ".csv":
        frame = pd.read_csv(buffer, sep=None, engine="python")
    elif suffix == ".tsv":
        frame = pd.read_csv(buffer, sep="\t")
    elif suffix in {".xlsx", ".xls"}:
        sheets = pd.read_excel(buffer, sheet_name=None)
        if not sheets:
            return pd.DataFrame()
        frame = max(sheets.values(), key=len)
    elif suffix == ".json":
        try:
            frame = pd.read_json(buffer)
        except ValueError:
            frame = pd.read_json(BytesIO(raw_bytes), lines=True)
    elif suffix == ".parquet":
        frame = pd.read_parquet(buffer)
    else:
        raise ValueError(f"Unsupported file type {suffix!r}")

    if {"order_id", "revenue", "is_valid_order"}.issubset(frame.columns):
        prepared = frame.copy()
        if "order_date" in prepared.columns:
            prepared["order_date"] = pd.to_datetime(prepared["order_date"], errors="coerce")
        prepared["revenue"] = pd.to_numeric(prepared["revenue"], errors="coerce")
        return prepared.reset_index(drop=True)
    return clean_table(frame, Path(name).stem).cleaned


def _reset_filter_state() -> None:
    """Clear stored sidebar filter widget values so defaults reapply."""
    for key in ("_filter_dates", "_filter_categories", "_filter_region_level", "_filter_regions"):
        st.session_state.pop(key, None)


def apply_theme() -> None:
    """Apply a clean, simple light-blue and white theme across every dashboard page."""
    st.markdown(
        """
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@600;700&display=swap');

        :root {
            --bg-main: #EEF4FC;
            --bg-card: #FFFFFF;
            --bg-sidebar: #F8FBFF;
            --blue-primary: #2563EB;
            --blue-mid: #3B82F6;
            --blue-light: #DBEAFE;
            --ink: #172033;
            --muted: #64748B;
            --border: #DCE6F5;
        }

        html, body, [class*="css"], .stApp {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
            color: var(--ink);
        }
        .stApp {
            background: linear-gradient(180deg, #E8F1FC 0%, #F3F7FE 55%, #FFFFFF 100%);
            overflow-x: clip;
        }
        h1, h2, h3, .hero-title, .section-title, .kpi-value {
            font-family: 'Poppins', 'Inter', sans-serif;
        }
        [data-testid="stHeader"] {
            background: rgba(238, 244, 252, 0.85);
            backdrop-filter: blur(8px);
        }
        .block-container {
            padding-top: 1.35rem;
            padding-bottom: 2.5rem;
            max-width: 1340px;
        }

        /* Clean light-blue & white sidebar */
        [data-testid="stSidebar"] {
            background: #FFFFFF;
            border-right: 1px solid var(--border);
        }
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3 {
            color: var(--ink);
            font-size: 1.02rem;
            font-weight: 700;
        }

        /* Clean text-only sidebar navigation (no boxed icons) */
        [data-testid="stSidebarNav"] {
            padding-top: 0.75rem;
            padding-bottom: 0.4rem;
        }
        [data-testid="stSidebarNavItems"] {
            gap: 0.2rem;
            padding: 0 0.55rem;
        }
        [data-testid="stSidebarNavLink"] {
            border-radius: 10px !important;
            padding: 0.48rem 0.8rem !important;
            margin: 0.08rem 0 !important;
            color: #334155 !important;
            font-weight: 500 !important;
            transition: background-color 0.16s ease, color 0.16s ease !important;
        }
        [data-testid="stSidebarNavLink"]:not([aria-current="page"]):hover {
            background: #EFF6FF !important;
            color: var(--blue-primary) !important;
        }
        [data-testid="stSidebarNavLink"][aria-current="page"] {
            background: linear-gradient(135deg, #2563EB 0%, #3B82F6 100%) !important;
            color: #FFFFFF !important;
            box-shadow: 0 4px 12px rgba(37, 99, 235, 0.22);
        }
        [data-testid="stSidebarNavLink"][aria-current="page"] span {
            color: #FFFFFF !important;
            font-weight: 600 !important;
        }
        [data-testid="stSidebarNavSeparator"] {
            border-color: var(--border) !important;
            margin: 0.5rem 0.75rem !important;
        }

        /* Sidebar uploader & buttons */
        [data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"] {
            background: #F8FBFF;
            border: 1.5px dashed #93C5FD;
            border-radius: 12px;
            padding: 0.75rem;
            transition: border-color 0.18s ease, background-color 0.18s ease;
        }
        [data-testid="stSidebar"] [data-testid="stFileUploaderDropzone"]:hover {
            border-color: var(--blue-primary);
            background: #EFF6FF;
        }
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"],
        [data-testid="stDownloadButton"] button {
            border-radius: 10px;
            border: 1px solid #BFDBFE;
            font-weight: 600;
            color: var(--blue-primary);
            background: #F8FBFF;
            transition: all 0.16s ease;
        }
        [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover,
        [data-testid="stDownloadButton"] button:hover {
            border-color: var(--blue-primary);
            color: #FFFFFF;
            background: var(--blue-primary);
        }

        /* Clean white filter inputs with light-blue focus */
        [data-testid="stSidebar"] [data-baseweb="select"] > div,
        [data-testid="stSidebar"] [data-baseweb="input"] > div,
        [data-testid="stSidebar"] [data-testid="stDateInput"] > div > div {
            background-color: #FFFFFF !important;
            border-radius: 10px !important;
            border: 1px solid #CBD5E1 !important;
        }
        [data-testid="stSidebar"] [data-baseweb="select"] > div:focus-within,
        [data-testid="stSidebar"] [data-baseweb="input"] > div:focus-within {
            border-color: var(--blue-primary) !important;
            box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.15) !important;
        }
        [data-baseweb="tag"] {
            background-color: #DBEAFE !important;
            color: #1D4ED8 !important;
            border-radius: 7px !important;
            font-weight: 600 !important;
        }

        /* Simple mid-level light blue hero header with white text */
        .hero-banner {
            background: linear-gradient(125deg, #2563EB 0%, #3B82F6 52%, #60A5FA 100%);
            border-radius: 16px;
            padding: 1.6rem 2rem;
            margin-bottom: 1rem;
            box-shadow: 0 8px 24px rgba(37, 99, 235, 0.16);
        }
        .hero-eyebrow {
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.1em;
            text-transform: uppercase;
            color: #EFF6FF;
            background: rgba(255, 255, 255, 0.18);
            padding: 0.22rem 0.68rem;
            border-radius: 999px;
            margin-bottom: 0.55rem;
        }
        .hero-banner h1.hero-title {
            color: #FFFFFF !important;
            font-size: 1.95rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            line-height: 1.18;
            margin: 0 0 0.35rem 0;
        }
        .hero-banner p.hero-subtitle {
            color: rgba(255, 255, 255, 0.92) !important;
            font-size: 0.95rem;
            margin: 0;
            line-height: 1.45;
        }

        /* Status & filter strip */
        .filter-strip {
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem 1rem;
            padding: 0.5rem 0.2rem 0.85rem 0.2rem;
            border-bottom: 1px solid var(--border);
            margin-bottom: 1.2rem;
        }
        .filter-count {
            font-size: 0.95rem;
            color: var(--muted);
        }
        .filter-count strong {
            color: var(--blue-primary);
            font-weight: 700;
        }
        .filter-meta {
            font-size: 0.84rem;
            color: var(--muted);
            margin-top: 0.1rem;
        }
        .source-badge {
            display: inline-block;
            background: #FFFFFF;
            color: var(--blue-primary);
            border: 1px solid #BFDBFE;
            font-size: 0.78rem;
            font-weight: 600;
            padding: 0.22rem 0.72rem;
            border-radius: 999px;
        }

        /* Section headers */
        .section-header {
            display: flex;
            align-items: stretch;
            gap: 0.7rem;
            margin: 1.4rem 0 0.75rem 0;
        }
        .section-bar {
            width: 4px;
            border-radius: 4px;
            background: linear-gradient(180deg, #2563EB 0%, #60A5FA 100%);
            flex-shrink: 0;
        }
        .section-title {
            color: var(--ink) !important;
            font-size: 1.18rem;
            font-weight: 700;
            line-height: 1.2;
            margin: 0;
        }
        .section-sub {
            color: var(--muted);
            font-size: 0.87rem;
            margin: 0.18rem 0 0 0;
        }

        /* Simple clean white KPI cards */
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: 1rem;
            margin-bottom: 0.5rem;
        }
        .kpi-card {
            background: #FFFFFF;
            border: 1px solid var(--border);
            border-top: 3px solid var(--kpi-accent, #2563EB);
            border-radius: 14px;
            padding: 1.05rem 1.2rem;
            box-shadow: 0 3px 12px rgba(23, 32, 51, 0.05);
            transition: transform 0.16s ease, box-shadow 0.16s ease;
        }
        .kpi-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(37, 99, 235, 0.10);
        }
        .kpi-label {
            display: block;
            font-size: 0.84rem;
            font-weight: 600;
            color: var(--muted);
            margin-bottom: 0.45rem;
        }
        .kpi-value {
            font-size: 1.75rem;
            font-weight: 700;
            color: var(--ink);
            letter-spacing: -0.02em;
            line-height: 1.15;
            word-break: break-word;
        }
        .kpi-trend {
            display: inline-flex;
            align-items: center;
            gap: 0.25rem;
            margin-top: 0.5rem;
            padding: 0.15rem 0.52rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 600;
        }
        .kpi-trend.up {
            background: #ECFDF5;
            color: #0F766E;
            border: 1px solid #A7F3D0;
        }
        .kpi-trend.down {
            background: #FCE7F3;
            color: #BE185D;
            border: 1px solid #FBCFE8;
        }
        .kpi-trend.neutral {
            background: #F1F5F9;
            color: #475569;
            border: 1px solid #E2E8F0;
        }

        /* Standard Streamlit metric cards */
        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid var(--border);
            border-top: 3px solid var(--blue-primary);
            padding: 0.95rem 1.1rem;
            border-radius: 14px;
            box-shadow: 0 3px 12px rgba(23, 32, 51, 0.05);
        }
        [data-testid="stMetricLabel"] {
            color: var(--muted);
            font-weight: 600;
        }
        [data-testid="stMetricValue"] {
            font-family: 'Poppins', 'Inter', sans-serif;
            color: var(--ink);
            font-weight: 700;
        }

        /* White chart & dataframe cards */
        [data-testid="stPlotlyChart"],
        [data-testid="stDataFrame"] {
            background: #FFFFFF;
            border: 1px solid var(--border);
            border-radius: 14px;
            padding: 0.65rem;
            box-shadow: 0 3px 12px rgba(23, 32, 51, 0.04);
        }

        /* Insight cards */
        .insight-card {
            background: #FFFFFF;
            border: 1px solid var(--border);
            border-left: 4px solid var(--blue-primary);
            border-radius: 10px;
            padding: 0.78rem 1rem;
            margin-bottom: 0.55rem;
            color: var(--ink);
            font-size: 0.94rem;
            line-height: 1.5;
        }

        /* Responsive breakpoints */
        @media (max-width: 1024px) {
            .kpi-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }
        @media (max-width: 640px) {
            .block-container {
                padding-left: 0.9rem;
                padding-right: 0.9rem;
            }
            .kpi-grid {
                grid-template-columns: 1fr;
            }
            .hero-banner {
                padding: 1.2rem 1.15rem;
            }
            .hero-banner h1.hero-title {
                font-size: 1.45rem;
            }
            .kpi-value {
                font-size: 1.5rem;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_hero(eyebrow: str, title: str, subtitle: str) -> None:
    """Render a clean mid-level light-blue hero banner with white text."""
    st.markdown(
        f"""
        <div class="hero-banner">
            <span class="hero-eyebrow">{eyebrow}</span>
            <h1 class="hero-title">{title}</h1>
            <p class="hero-subtitle">{subtitle}</p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_section(title: str, subtitle: Optional[str] = None) -> None:
    """Render a section heading with a clean blue accent bar."""
    sub_html = f'<p class="section-sub">{subtitle}</p>' if subtitle else ""
    st.markdown(
        f"""
        <div class="section-header">
            <div class="section-bar"></div>
            <div>
                <h2 class="section-title">{title}</h2>
                {sub_html}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_grid(cards: Sequence[Dict[str, Optional[str]]]) -> None:
    """Render clean white KPI cards without extra decorative icons."""
    html_cards: List[str] = []
    for card in cards:
        accent = card.get("accent", "#2563EB")
        trend_html = ""
        trend_text = card.get("trend_text")
        if trend_text:
            direction = card.get("trend_direction", "neutral")
            arrow = "▲" if direction == "up" else "▼" if direction == "down" else "•"
            trend_html = f'<div class="kpi-trend {direction}">{arrow} {trend_text}</div>'
        html_cards.append(
            f'<div class="kpi-card" style="--kpi-accent:{accent};">'
            f'  <span class="kpi-label">{card["label"]}</span>'
            f'  <div class="kpi-value">{card["value"]}</div>'
            f'  {trend_html}'
            f'</div>'
        )
    st.markdown(f'<div class="kpi-grid">{"".join(html_cards)}</div>', unsafe_allow_html=True)


def render_insights(insights: Sequence[str]) -> None:
    """Render plain-English insight items as clean white cards."""
    for item in insights:
        st.markdown(f'<div class="insight-card">{item}</div>', unsafe_allow_html=True)


def render_filter_status(
    total_rows: int,
    filtered_rows: int,
    source_label: str,
    date_range: Optional[Tuple[object, object]],
    options: Dict[str, object],
    categories: Sequence[str],
    region_level: Optional[str],
    regions: Sequence[str],
) -> None:
    """Render the record count, source badge, and active filter summary under the hero."""
    parts = []
    if date_range and options.get("date_min") and options.get("date_max"):
        if date_range[0] != options["date_min"] or date_range[1] != options["date_max"]:
            parts.append(f"Dates: {date_range[0]} to {date_range[1]}")
    if categories:
        parts.append(f"Category: {', '.join(categories[:3])}{'…' if len(categories) > 3 else ''}")
    if region_level and regions:
        parts.append(f"{region_level.title()}: {', '.join(regions[:3])}{'…' if len(regions) > 3 else ''}")
    filter_text = " · ".join(parts) if parts else "All filters · no restrictions"
    st.markdown(
        f"""
        <div class="filter-strip">
            <div>
                <div class="filter-count"><strong>{filtered_rows:,}</strong> matching sales rows of {total_rows:,}</div>
                <div class="filter-meta">{filter_text}</div>
            </div>
            <span class="source-badge">Dataset: {source_label}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )


def load_data_with_sidebar_upload() -> Tuple[pd.DataFrame, str]:
    """Render sidebar dataset uploader and return the active DataFrame and label."""
    with st.sidebar:
        st.header("Dashboard filters")
        uploaded = st.file_uploader(
            "Sales dataset",
            type=UPLOAD_TYPES,
            key="_dataset_uploader",
            help="Upload CSV, TSV, Excel (.xlsx/.xls), JSON, or Parquet sales files.",
        )
        if uploaded is not None:
            sig = (uploaded.name, uploaded.size)
            if st.session_state.get("_uploaded_signature") != sig:
                try:
                    prepared = _load_uploaded_file(uploaded)
                except Exception as exc:
                    st.error(f"Could not read `{uploaded.name}`: {exc}")
                else:
                    st.session_state["_uploaded_data"] = prepared
                    st.session_state["_uploaded_name"] = uploaded.name
                    st.session_state["_uploaded_signature"] = sig
                    _reset_filter_state()

        if "_uploaded_data" in st.session_state:
            name = st.session_state["_uploaded_name"]
            st.caption(f"Using uploaded file: **{name}**")
            if st.button("Clear uploaded file", width="stretch", key="_clear_upload_btn"):
                for key in ("_uploaded_data", "_uploaded_name", "_uploaded_signature"):
                    st.session_state.pop(key, None)
                _reset_filter_state()
                st.rerun()
            return st.session_state["_uploaded_data"], name

    data = load_dashboard_cached()
    return data, "Workspace data"


def render_sidebar_filters(
    data: pd.DataFrame,
    extra_controls: Optional[Callable[[], None]] = None,
) -> Tuple[pd.DataFrame, Dict[str, object], Optional[Tuple[object, object]], Sequence[str], Optional[str], Sequence[str]]:
    """Render Reset Filters + shared date/category/region filters in the sidebar."""
    options = filter_options(data)
    with st.sidebar:
        if st.button("Reset Filters", width="stretch", key="_reset_filters_btn"):
            _reset_filter_state()
            st.rerun()
        st.divider()
        if options["date_min"] is not None:
            default_dates = (options["date_min"], options["date_max"])
            cur = st.session_state.get("_filter_dates")
            if (
                not isinstance(cur, (tuple, list))
                or len(cur) != 2
                or cur[0] < options["date_min"]
                or cur[1] > options["date_max"]
            ):
                st.session_state["_filter_dates"] = default_dates
            chosen_dates = st.date_input(
                "Date range",
                min_value=options["date_min"],
                max_value=options["date_max"],
                key="_filter_dates",
            )
            date_range = tuple(chosen_dates) if isinstance(chosen_dates, (tuple, list)) and len(chosen_dates) == 2 else None
        else:
            st.caption("No usable order dates found.")
            date_range = None

        valid_cats = options["categories"]
        if "_filter_categories" in st.session_state:
            st.session_state["_filter_categories"] = [c for c in st.session_state["_filter_categories"] if c in valid_cats]
        categories = st.multiselect("Category", valid_cats, key="_filter_categories")

        levels = options["available_region_levels"]
        if levels:
            if st.session_state.get("_filter_region_level") not in levels:
                st.session_state["_filter_region_level"] = levels[0]
            region_level = st.selectbox("Region level", levels, format_func=str.title, key="_filter_region_level")
            valid_regions = options["regions"].get(region_level, [])
            if "_filter_regions" in st.session_state:
                st.session_state["_filter_regions"] = [r for r in st.session_state["_filter_regions"] if r in valid_regions]
            regions = st.multiselect("Region", valid_regions, key="_filter_regions")
        else:
            region_level = None
            regions = []

        if extra_controls is not None:
            st.divider()
            extra_controls()

        readme_path = PROJECT_ROOT / "README.md"
        if readme_path.exists():
            st.divider()
            st.download_button(
                "Download README.md",
                data=readme_path.read_bytes(),
                file_name="README.md",
                mime="text/markdown",
                width="stretch",
                key="_download_readme_btn",
            )

    filtered = filter_sales(data, date_range, categories, region_level, regions)
    return filtered, options, date_range, categories, region_level, regions


def render_chart(figure: go.Figure, area=None, key: str = None) -> None:
    """Apply clean light-blue & white Plotly layout without modebar icons."""
    figure.update_layout(
        template="plotly_white",
        colorway=PALETTE,
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font={"family": "Inter, Arial, sans-serif", "size": 13, "color": "#172033"},
        title={"font": {"family": "Poppins, Inter, sans-serif", "size": 17, "color": "#172033"}, "x": 0.01, "xanchor": "left"},
        margin={"l": 18, "r": 20, "t": 56, "b": 26},
        legend={"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1.0, "font": {"size": 12}},
        hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": "#BFDBFE", "font": {"color": "#172033", "size": 13}},
        hovermode=figure.layout.hovermode or "closest",
    )
    for axis_name in ("xaxis", "yaxis", "yaxis2"):
        axis = getattr(figure.layout, axis_name, None)
        if axis is None:
            continue
        title = str(axis.title.text or "").casefold()
        if any(word in title for word in ("revenue", "clv", "aov", "value", "amount")):
            axis.tickprefix = "₹"
            axis.tickformat = ",.2f"
        elif any(word in title for word in ("customers", "orders", "units", "days")):
            axis.tickformat = ",.0f"
        axis.showgrid = True
        axis.gridcolor = "#E8EDF4"
        axis.zerolinecolor = "#CBD5E1"
        axis.tickfont = {"color": "#475569"}
        axis.title.font = {"size": 12, "color": "#475569"}
    target = area if area is not None else st
    target.plotly_chart(
        figure,
        width="stretch",
        config={"displayModeBar": False, "displaylogo": False, "responsive": True},
        key=key,
    )


def dataframe_config(dataframe):
    """Create consistent localized number formats based on column names."""
    config = {}
    for column in dataframe.columns:
        name = str(column).casefold()
        if "share" in name or "rate" in name or "confidence" in name or "support" in name:
            config[column] = st.column_config.NumberColumn(format="percent")
        elif name.endswith("_pct") or name.endswith("(%)"):
            config[column] = st.column_config.NumberColumn(format="localized")
        elif any(token in name for token in ("revenue", "monetary", "clv", "aov", "amount", "price")):
            config[column] = st.column_config.NumberColumn(format="₹%.2f")
        elif any(token in name for token in ("orders", "customers", "units", "frequency")):
            config[column] = st.column_config.NumberColumn(format="localized")
    return config


def render_table(dataframe, area=None, **kwargs) -> None:
    """Render a table with consistent thousands separators and percentage fields."""
    target = area if area is not None else st
    kwargs.setdefault("width", "stretch")
    kwargs.setdefault("hide_index", True)
    kwargs.setdefault("column_config", dataframe_config(dataframe))
    target.dataframe(dataframe, **kwargs)
