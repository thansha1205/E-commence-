"""Streamlit dashboard entry point for e-commerce sales analytics."""

import streamlit as st

from src.dashboard import dashboard_analysis, filter_options, filter_sales


st.set_page_config(page_title="E-commerce Sales Dashboard", page_icon="📊", layout="wide")
from dashboard.ui import apply_theme, load_dashboard_cached, render_chart, render_table
apply_theme()


def load_data():
    """Cache source loading and preparation between Streamlit reruns."""
    return load_dashboard_cached()


def main():
    """Render the filtered overview dashboard."""
    st.title("E-commerce Sales Dashboard")
    try:
        data = load_data()
    except (FileNotFoundError, ValueError) as exc:
        st.error(f"Could not load sales data: {exc}")
        st.info("Add supported source files under data/raw or prepared files under data/processed.")
        return
    if data.empty:
        st.info("No sales data found. Add a CSV, Excel, JSON, or Parquet file under data/raw or data/processed.")
        return

    options = filter_options(data)
    with st.sidebar:
        st.header("Filters")
        if options["date_min"] is not None:
            selected_dates = st.date_input("Date range", value=(options["date_min"], options["date_max"]), min_value=options["date_min"], max_value=options["date_max"])
            date_range = tuple(selected_dates) if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2 else None
        else:
            st.caption("No usable order dates found.")
            date_range = None
        categories = st.multiselect("Category", options["categories"])
        levels = options["available_region_levels"]
        region_level = st.selectbox("Region level", levels, format_func=str.title) if levels else None
        regions = st.multiselect("Region", options["regions"].get(region_level, [])) if region_level else []

    filtered = filter_sales(data, date_range, categories, region_level, regions)
    if filtered.empty:
        st.info("No sales match the selected filters. Adjust the date, category, or region filters.")
        return

    try:
        analysis = dashboard_analysis(filtered)
    except (KeyError, ValueError) as exc:
        st.error(f"The selected data cannot be analyzed: {exc}")
        return
    if analysis.get("empty"):
        st.info("No sales match the selected filters. Adjust the filters and try again.")
        return

    st.subheader("Sales overview")
    kpis = analysis["kpis"]
    cards = st.columns(4)
    cards[0].metric("Revenue", f"{kpis['total_revenue']:,.2f}")
    cards[1].metric("Orders", f"{kpis['total_orders']:,}")
    cards[2].metric("Customers", f"{kpis['total_customers']:,}")
    cards[3].metric("AOV", f"{kpis['average_order_value']:,.2f}")

    st.subheader("Monthly trend and yearly summary")
    if "trend_error" in analysis:
        st.info(f"Trend charts are unavailable: {analysis['trend_error']}")
    elif "monthly_revenue" in analysis["trend_charts"]:
        render_chart(analysis["trend_charts"]["monthly_revenue"])
        render_table(analysis["yearly"].reset_index())

    st.subheader("Products and categories")
    if "product_error" in analysis:
        st.info(f"Product charts are unavailable: {analysis['product_error']}")
    else:
        left, right = st.columns(2)
        render_chart(analysis["product_charts"]["top_products"], area=left)
        render_chart(analysis["product_charts"]["top_categories"], area=right)

    st.subheader("Sales by region")
    if "geo_error" in analysis:
        st.info(f"Regional charts are unavailable: {analysis['geo_error']}")
    elif analysis["geo_charts"]:
        charts = analysis["geo_charts"]
        preferred = [key for key in ("state_revenue", "country_revenue", "city_revenue", "country_choropleth", "state_choropleth") if key in charts]
        for key in preferred:
            render_chart(charts[key])
    else:
        st.info("No state or country fields are available for regional analysis.")

    st.subheader("New vs repeat customers")
    if "customer_error" in analysis:
        st.info(f"Customer chart is unavailable: {analysis['customer_error']}")
    elif "customer_chart" in analysis:
        render_chart(analysis["customer_chart"])
        overall = analysis["customer_overall"]
        left, right = st.columns(2)
        left.metric("Repeat purchase rate", f"{overall['repeat_purchase_rate']:.1%}")
        right.metric("Average orders per customer", f"{overall['average_orders_per_customer']:.2f}")
        for insight in analysis["customer_insights"]:
            st.write(f"• {insight}")


if __name__ == "__main__":
    main()
