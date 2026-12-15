# Cleaning log

Source: `data/raw/`. Raw source files were not modified.

## Rules and missing-value strategy

- Exact duplicate rows: retain the first identical row.
- Duplicate order lines: use `(order_id, order_item_id)` when available; otherwise `(order_id, product_id)`, retaining the first. The fallback assumes one product row per order.
- Missing identifier keys: preserve rows in a matching `_quarantine.csv` file and exclude them from the cleaned output.
- Other missing values: retain and add `has_missing_values` and `missing_fields`; missing quantity/price also sets `revenue_unavailable_flag`.
- Date values that fail parsing become `NaT`, remain in the cleaned output, and are counted in this log.
- Discount assumption for revenue: a value from 0 to 1 is a fraction; a value above 1 through 100 is a percentage. Missing discounts are treated as zero; out-of-range discounts produce null revenue. Freight is excluded unless documented in the source/business rules.
- Text fields have whitespace normalized; status/payment/category/city/state casing is standardized where recognized. Category taxonomy variants are not semantically merged.

## Table row counts

| Table | Input rows | Clean rows | Quarantined rows |
|---|---:|---:|---:|
| `sample_ecommerce_sales` | 388 | 388 | 0 |

## `sample_ecommerce_sales` steps

| Step | Before | After | Removed | Detail |
|---|---:|---:|---:|---|
| Remove exact duplicate rows | 388 | 388 | 0 | Drop fully identical rows; retain first occurrence. |
| Remove duplicate order lines | 388 | 388 | 0 | Duplicate key: ['order_id', 'order_item_id']; retain first occurrence. |
| Standardize text and parse dates | 388 | 388 | 0 | Whitespace/case normalization applied; parsed date columns: ['order_date', 'delivery_date', 'estimated_delivery_date']. |
| Quarantine rows with missing key fields | 388 | 388 | 0 | Missing keys: ['order_id', 'order_item_id', 'customer_id', 'product_id']; excluded from clean output and preserved in quarantine output (0 rows). |
| Missing values: delivery_date | 388 | 388 | 0 | 33 nulls in clean rows; strategy: retain as NaT and flag; 0 non-null parse failures. |
| Missing values: review_score | 388 | 388 | 0 | 9 nulls in clean rows; strategy: retain and identify in missing_fields. |
| Handle missing values | 388 | 388 | 0 | Missing non-key values retained and flagged in has_missing_values/missing_fields; missing quantity or unit price flagged for unavailable revenue. |
| Add order flags and derived columns | 388 | 388 | 0 | Added validity flags, order_month, order_year, revenue, and delivery_days where source columns permit. |
