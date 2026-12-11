# Cleaning log

Source: `data/raw/`. Raw source files were not modified.

No supported input tables were available when this log was created because `data/raw/` is currently empty. No row-level cleaning steps could be run. Run `python -m src.clean_data` after placing the source data in `data/raw/`; this file will then be replaced with per-table row counts before and after every step.

## Rules and missing-value strategy

- Exact duplicate rows: retain the first identical row.
- Duplicate order lines: use `(order_id, order_item_id)` when available; otherwise `(order_id, product_id)`, retaining the first. The fallback assumes one product row per order.
- Missing identifier keys: preserve rows in a matching `_quarantine.csv` file and exclude them from the cleaned output.
- Other missing values: retain and add `has_missing_values` and `missing_fields`; missing quantity or unit price also sets `revenue_unavailable_flag`.
- Unparseable dates: retain as `NaT`, expose a row flag, and count them in the generated log.
- Revenue discount assumption: values from 0 to 1 are fractions; values above 1 through 100 are percentages. Missing discounts are treated as zero; out-of-range discounts produce null revenue. Freight is excluded unless documented in the source/business rules.
- Text fields: trim and collapse whitespace. Standardize status, payment, category, city, and state casing. Category labels are not semantically merged without a documented category mapping.

## Table row counts

| Table | Input rows | Clean rows | Quarantined rows |
|---|---:|---:|---:|
| _No supported input tables found_ | 0 | 0 | 0 |
