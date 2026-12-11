# E-commerce Sales Analytics

A Python analytics project for cleaning order data, calculating sales and customer KPIs, and exploring product, geography, payment, delivery, returns, discount, RFM, basket, forecast, and customer lifetime value analyses. The Streamlit dashboard loads the largest usable prepared sales table and shares date, category, and region filters across its pages.

## Screenshots

Add screenshots after loading a representative dataset and running the dashboard. Keep image files in `reports/screenshots/`.

> Screenshot placeholder — overview dashboard. Add `reports/screenshots/overview.png` after loading representative data.

> Screenshot placeholder — analytics page. Add `reports/screenshots/analytics.png` after loading representative data.

## Setup

Requires Python 3.10 or newer. From the repository root:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Put original CSV, TSV, Excel, JSON, or Parquet files in `data/raw/`. The cleaning pipeline reads those files and writes prepared tables to `data/processed/`; it does not modify the source files.

```powershell
python -m src.clean_data
```

Check `reports/cleaning_log.md` for row counts, cleaning steps, and quarantined records. Then launch the app from the repository root:

```powershell
streamlit run dashboard/app.py
```

Streamlit opens the dashboard in a browser. Its multipage navigation contains Overview plus Payments, Delivery, Returns, Discounts, RFM, Bought Together, Forecast, and CLV. Each analysis page has date, category, and state/country filters when those fields are available.

Run tests with:

```powershell
python -m pytest -q
```

## Data dictionary

The cleaner maps common source-column aliases to canonical fields where supported. Analysis functions use these canonical names:

| Field | Meaning |
|---|---|
| `order_id` | Transaction/order identifier; counts use distinct IDs. |
| `order_item_id` | Optional line identifier used to detect duplicate order lines. |
| `customer_id` | Customer identifier used for unique-customer and customer-level analyses. |
| `order_date` | Order timestamp/date used for periods, cohorts, RFM, delivery, and forecasting. |
| `delivery_date` | Actual delivery date. |
| `estimated_delivery_date` | Optional promised/estimated date used for late-delivery calculations. |
| `order_status` | Source order state; normalized status is used when no validity flag exists. |
| `is_valid_order` | Boolean validity flag added by cleaning; excluded cancellation, return, and failed statuses are false. |
| `product_id`, `product_name` | Product key and display name for product and basket analysis. |
| `category` | Product category used for filtering and category analysis. |
| `quantity` | Units on a sales line. |
| `unit_price` | Source unit price used with quantity and discount to derive line revenue. |
| `discount` | Discount as a fraction from 0–1 or percentage from 1–100, per cleaner assumption. |
| `revenue` | Derived or supplied line revenue; sales metrics sum this field over valid rows. |
| `payment_method` | Optional payment method/type used in payment summaries. |
| `installments` | Optional installment count/flag used for installment usage. |
| `city`, `state`, `country` | Optional geography fields. State/country code fields enable maps when present. |
| `review_score` | Optional numeric customer review/rating used in delivery analysis. |

Source schemas differ. Review `reports/cleaning_log.md`; map additional names in `src/config.py` or extend the alias list in `src/clean_data.py` when needed.

## Business definitions

- **Valid sales rows:** rows marked `is_valid_order=True`; otherwise, rows whose status is not cancelled, returned, or failed. Invalid rows do not contribute to standard sales KPIs.
- **Revenue:** sum of `revenue` on valid sales rows. When derived by the cleaner, it is quantity × unit price × (1 − discount); missing discounts are treated as zero, percentage values are converted to fractions, and freight is excluded unless business rules say otherwise.
- **Orders:** distinct non-null `order_id` values among valid rows.
- **Customers:** distinct non-null `customer_id` values with a valid order.
- **AOV:** valid-row revenue divided by distinct valid orders; zero when there are no valid orders.
- **New/repeat customer:** new in the period of the first valid purchase; repeat in later periods in which the customer orders.
- **RFM:** recency is calendar days since the last valid order, frequency is distinct valid orders, and monetary is valid revenue. Default reference date is one day after the latest valid order date. Quantile scores are 1–5 with rank-based tie handling.
- **Cancellation/return rates:** distinct cancelled orders divided by non-failed orders; returned orders divided by non-failed, non-cancelled orders. Revenue loss is recorded revenue on cancelled and returned orders. These are documented fallback definitions because no `PROJECT_DETAILS.md` was present in the repository.
- **Discount buckets:** none = 0%; low = >0–10%; medium = >10–25%; high = >25%. Overall orders use the quantity-weighted average line discount.
- **Basket rules:** each order is a binary set of distinct products. Default minimum support is `max(0.5%, 3 / eligible multi-item orders)`; fewer than 20 multi-item orders are flagged as exploratory.
- **CLV:** historical CLV is total valid revenue per customer. Formula CLV assumptions and optional BG/NBD + Gamma-Gamma estimates are stated on the CLV page.

## Project structure

```text
dashboard/
  app.py                 Streamlit overview and multipage entry point
  pages/                 Payments, Delivery, Returns, Discounts, RFM,
                         Bought Together, Forecast, and CLV pages
data/
  raw/                   Original source files (read-only to cleaner)
  processed/             Cleaned tables and quarantine outputs
notebooks/               Profiling, KPI, and sales-trend notebooks
reports/                 Cleaning log, data-quality notes, insights summary
src/
  analysis/              Reusable analysis functions and charts
  basket.py              Apriori and association-rule analysis
  clean_data.py          Cleaning and audit pipeline
  clv.py                 Historical/formula/predictive CLV and cohorts
  dashboard.py           Loading, shared filters, analysis orchestration
  forecast.py            Monthly revenue model comparison and forecast
  kpis.py                Core sales KPIs
  load_data.py           Supported file readers
  rfm.py                 RFM scoring and segments
tests/                   Unit tests for cleaning, KPIs, filters, customers, RFM
```

## Limitations and interpretation

- The repository currently has no raw or processed sales data. The cleaning log reports 0 input tables and 0 rows, so dashboard results and business conclusions cannot yet be computed for a real dataset.
- No `PROJECT_DETAILS.md` was found. Where a business definition was needed, the implementation documents the assumption in code and on the relevant page; confirm these definitions with the business owner before operational use.
- Monthly forecasting drops incomplete first/last months. Holdout metrics are unstable with short history; annual seasonality requires at least 24 complete months. Forecast intervals are approximate residual-based ranges, not guarantees.
- Category- and region-level measures depend on source consistency. Customers can appear in multiple geographies or cohorts; summed group counts may exceed unique overall counts.
- Discount comparisons and delivery/review correlations are observational. They do not prove that a discount or delivery time caused a change in revenue or rating.
- Predictive CLV is optional and depends on `lifetimes` fitting the selected data; model-based values are not guaranteed future revenue.
- Market-basket rules are unreliable with few multi-item orders and are shown with a low-sample warning.
- Source aliases and assumptions may need adjustment for datasets with different order status, revenue, discount, payment, or delivery semantics.
