"""Clean tabular e-commerce data while retaining an audit trail.

Duplicate order lines use ``(order_id, order_item_id)`` when an item/line ID is
available, otherwise ``(order_id, product_id)``. The fallback assumes one row
per product per order; if a source permits repeated product lines, map its line
identifier before cleaning. Rows with missing identifier keys are retained in
per-table quarantine files rather than silently discarded.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, Union

import pandas as pd

from src.config import (
    COLUMN_MAPPING,
    INVALID_ORDER_STATUSES,
    PROCESSED_DATA_DIR,
    RAW_DATA_DIR,
    REPORTS_DIR,
)
from src.load_data import load_all_data


ALIASES = {
    "order_id": ("orderid", "transactionid", "invoiceid"),
    "order_item_id": ("orderitemid", "itemid", "lineid", "orderlineid"),
    "customer_id": ("customerid", "userid", "buyerid"),
    "product_id": ("productid", "sku", "itemsku"),
    "order_status": ("orderstatus", "status", "fulfillmentstatus"),
    "order_date": ("orderdate", "orderpurchasedate", "orderpurchasetimestamp", "purchasedate", "createdat"),
    "delivery_date": ("deliverydate", "delivereddate", "orderdeliveredcustomerdate", "orderdeliveredcustomerdatetime", "deliveredat"),
    "quantity": ("quantity", "qty", "units"),
    "unit_price": ("unitprice", "price", "itemprice", "productprice"),
    "discount": ("discount", "discountpercent", "discountpct", "discountrate"),
    "category": ("category", "categoryname", "productcategory"),
    "city": ("city", "customer city", "customer_city"),
    "state": ("state", "province", "regionstate"),
}

KEY_CANDIDATES = (
    "order_id", "order_item_id", "customer_id", "product_id", "review_id", "payment_id"
)
DATE_TOKENS = ("date", "time", "timestamp", "created_at", "updated_at")
STATUS_ALIASES = {"canceled": "cancelled", "cancel": "cancelled", "return": "returned"}


@dataclass
class CleaningResult:
    """Clean and quarantined rows plus auditable step counts for one table."""

    cleaned: pd.DataFrame
    quarantined: pd.DataFrame
    steps: List[Dict[str, Union[str, int]]]


def _normalized_name(name: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _resolve_columns(
    frame: pd.DataFrame, column_mapping: Optional[Mapping[str, Optional[str]]] = None
) -> Dict[str, str]:
    """Resolve canonical names from explicit mappings, then common aliases."""
    mapping = dict(COLUMN_MAPPING)
    if column_mapping:
        mapping.update(column_mapping)
    normalized_columns = {_normalized_name(col): col for col in frame.columns}
    resolved: Dict[str, str] = {}
    for canonical, source_name in mapping.items():
        if source_name is not None and source_name in frame.columns:
            resolved[canonical] = source_name
            continue
        canonical_normalized = _normalized_name(canonical)
        if canonical_normalized in normalized_columns:
            resolved[canonical] = normalized_columns[canonical_normalized]
            continue
        for alias in ALIASES.get(canonical, ()):
            alias_normalized = _normalized_name(alias)
            if alias_normalized in normalized_columns:
                resolved[canonical] = normalized_columns[alias_normalized]
                break
    return resolved


def _add_step(
    steps: List[Dict[str, Union[str, int]]], label: str, before: int, after: int, detail: str
) -> None:
    steps.append({"step": label, "before": before, "after": after, "removed": before - after, "detail": detail})


def _parse_dates(values: pd.Series) -> pd.Series:
    """Parse mixed date strings, with a fallback for older pandas releases."""
    try:
        return pd.to_datetime(values, errors="coerce", format="mixed")
    except (TypeError, ValueError):
        return pd.to_datetime(values, errors="coerce")


def _normalize_text(frame: pd.DataFrame, resolved: Mapping[str, str]) -> None:
    """Trim text and apply consistent casing to common business dimensions."""
    for col in frame.columns:
        if (pd.api.types.is_object_dtype(frame[col]) or pd.api.types.is_string_dtype(frame[col])
                or isinstance(frame[col].dtype, pd.CategoricalDtype)):
            values = frame[col].astype("string").str.strip().str.replace(r"\s+", " ", regex=True)
            values = values.mask(values.eq(""), pd.NA)
            canonical = next((key for key, value in resolved.items() if value == col), None)
            if canonical == "order_status" or "status" in str(col).lower():
                values = values.str.casefold().replace(STATUS_ALIASES)
            elif canonical == "category" or "category" in str(col).lower() or "payment" in str(col).lower():
                values = values.str.title()
            elif canonical == "city" or str(col).lower() in {"city", "customer_city"}:
                values = values.str.title()
            elif canonical == "state" or "state" in str(col).lower() or str(col).lower() == "province":
                values = values.map(lambda value: value.upper() if isinstance(value, str) and len(value) == 2 else value.title() if isinstance(value, str) else value)
            frame[col] = values


def clean_table(
    data: pd.DataFrame,
    table_name: str = "table",
    column_mapping: Optional[Mapping[str, Optional[str]]] = None,
) -> CleaningResult:
    """Clean a table and return clean rows, key-invalid quarantine rows, and log.

    Exact duplicate rows are removed first. Duplicate item rows use the line key
    described in the module docstring. All key-invalid rows are kept in the
    quarantine output. Other nulls remain visible and receive row-level flags.
    """
    frame = data.copy(deep=True)
    original_count = len(frame)
    steps: List[Dict[str, Union[str, int]]] = []
    quarantine = pd.DataFrame(columns=list(frame.columns) + ["_quarantine_reason"])

    before = len(frame)
    frame = frame.drop_duplicates(keep="first").copy()
    _add_step(steps, "Remove exact duplicate rows", before, len(frame), "Drop fully identical rows; retain first occurrence.")

    resolved = _resolve_columns(frame, column_mapping)
    line_id = resolved.get("order_item_id")
    order_id = resolved.get("order_id")
    product_id = resolved.get("product_id")
    line_key = [order_id, line_id] if order_id and line_id else [order_id, product_id] if order_id and product_id else []
    if line_key:
        before = len(frame)
        keyed = frame[line_key].notna().all(axis=1)
        duplicate_mask = pd.Series(False, index=frame.index)
        duplicate_mask.loc[keyed] = frame.loc[keyed].duplicated(subset=line_key, keep="first")
        frame = frame.loc[~duplicate_mask].copy()
        _add_step(steps, "Remove duplicate order lines", before, len(frame), f"Duplicate key: {line_key}; retain first occurrence.")
    else:
        _add_step(steps, "Check duplicate order lines", len(frame), len(frame), "Skipped: order and line/product keys were not both identified.")

    before = len(frame)
    _normalize_text(frame, resolved)
    date_columns = [col for col in frame.columns if any(token in str(col).lower() for token in DATE_TOKENS)]
    date_errors: Dict[str, int] = {}
    date_error_masks: Dict[str, pd.Series] = {}
    for col in date_columns:
        original_non_null = frame[col].notna()
        parsed = _parse_dates(frame[col])
        date_error_masks[str(col)] = original_non_null & parsed.isna()
        date_errors[str(col)] = int(date_error_masks[str(col)].sum())
        frame[col] = parsed
    _add_step(steps, "Standardize text and parse dates", before, len(frame), f"Whitespace/case normalization applied; parsed date columns: {date_columns or 'none'}.")

    # Canonical labels make downstream calculations consistent without discarding source columns.
    for canonical, source_col in list(resolved.items()):
        if canonical != source_col and canonical not in frame.columns:
            frame[canonical] = frame[source_col]
            resolved[canonical] = canonical

    # Quarantine rows missing an available identifier key. These rows remain preserved
    # in the generated _quarantine output; the clean file has complete key fields.
    key_columns = [resolved[name] for name in KEY_CANDIDATES if name in resolved and resolved[name] in frame.columns]
    key_columns = list(dict.fromkeys(key_columns))
    key_missing = frame[key_columns].isna().any(axis=1) if key_columns else pd.Series(False, index=frame.index)
    reasons = pd.Series("", index=frame.index, dtype="string")
    if key_columns and key_missing.any():
        reasons.loc[key_missing] = "missing key field(s): " + frame.loc[key_missing, key_columns].isna().apply(lambda row: ", ".join(row.index[row].astype(str)), axis=1)
    quarantine = frame.loc[key_missing].copy()
    quarantine["_quarantine_reason"] = reasons.loc[key_missing]
    before = len(frame)
    frame = frame.loc[~key_missing].copy()
    _add_step(steps, "Quarantine rows with missing key fields", before, len(frame), f"Missing keys: {key_columns or 'none'}; excluded from clean output and preserved in quarantine output ({int(key_missing.sum())} rows).")

    # Missing non-key values are retained and exposed with row-level flags.
    for col in key_columns:
        missing_count = int(quarantine[col].isna().sum())
        if missing_count:
            steps.append({"step": f"Missing values: {col}", "before": before, "after": len(frame), "removed": before - len(frame), "detail": f"{missing_count} missing key values; affected rows preserved in quarantine."})
    date_column_names = set(date_columns)
    for col in frame.columns:
        missing_count = int(frame[col].isna().sum())
        if not missing_count:
            continue
        if col in key_columns:
            strategy = "key-invalid rows are preserved in quarantine"
        elif col in date_column_names:
            parse_failures = date_errors.get(str(col), 0)
            strategy = f"retain as NaT and flag; {parse_failures} non-null parse failures"
        elif col == resolved.get("discount"):
            strategy = "retain the source null and treat as zero discount in revenue calculation"
        elif col in {resolved.get("quantity"), resolved.get("unit_price")}:
            strategy = "retain and flag; revenue is unavailable for affected rows"
        else:
            strategy = "retain and identify in missing_fields"
        steps.append({"step": f"Missing values: {col}", "before": len(frame), "after": len(frame), "removed": 0, "detail": f"{missing_count} nulls in clean rows; strategy: {strategy}."})
    frame["has_missing_values"] = frame.isna().any(axis=1)
    frame["missing_fields"] = (
        pd.Series("", index=frame.index, dtype="string")
        if frame.empty
        else frame.apply(lambda row: ", ".join(str(col) for col in frame.columns if pd.isna(row[col])), axis=1)
    )
    frame["date_parse_error_flag"] = False
    for col, error_mask in date_error_masks.items():
        frame["date_parse_error_flag"] |= error_mask.reindex(frame.index, fill_value=False)
    numeric_fields = [resolved[name] for name in ("quantity", "unit_price") if name in resolved]
    frame["revenue_unavailable_flag"] = frame[numeric_fields].isna().any(axis=1) if numeric_fields else True
    missing_detail = "Missing non-key values retained and flagged in has_missing_values/missing_fields; missing quantity or unit price flagged for unavailable revenue."
    _add_step(steps, "Handle missing values", len(frame), len(frame), missing_detail)
    for col, count in date_errors.items():
        if count:
            steps.append({"step": f"Date parse warnings: {col}", "before": original_count, "after": original_count, "removed": 0, "detail": f"{count} originally non-null values could not be parsed and became NaT; rows retained and flagged where date columns are missing."})

    status_col = resolved.get("order_status")
    if status_col and status_col in frame.columns:
        normalized_status = frame[status_col].astype("string").str.casefold().replace(STATUS_ALIASES)
        frame["is_cancelled"] = normalized_status.eq("cancelled").fillna(False)
        frame["is_returned"] = normalized_status.eq("returned").fillna(False)
        invalid_statuses = {str(status).casefold() for status in INVALID_ORDER_STATUSES}
        frame["is_valid_order"] = ~normalized_status.isin(invalid_statuses) & normalized_status.notna()
    else:
        frame["is_cancelled"] = False
        frame["is_returned"] = False
        frame["is_valid_order"] = True

    order_date = resolved.get("order_date")
    delivery_date = resolved.get("delivery_date")
    if order_date and order_date in frame.columns:
        frame["order_month"] = frame[order_date].dt.to_period("M").astype("string")
        frame["order_year"] = frame[order_date].dt.year.astype("Int64")
    else:
        frame["order_month"] = pd.Series(pd.NA, index=frame.index, dtype="string")
        frame["order_year"] = pd.Series(pd.NA, index=frame.index, dtype="Int64")
    if order_date and delivery_date and order_date in frame.columns and delivery_date in frame.columns:
        frame["delivery_days"] = (frame[delivery_date] - frame[order_date]).dt.total_seconds() / 86400
    else:
        frame["delivery_days"] = pd.Series(pd.NA, index=frame.index, dtype="Float64")

    quantity_col = resolved.get("quantity")
    price_col = resolved.get("unit_price")
    discount_col = resolved.get("discount")
    if quantity_col and price_col and quantity_col in frame.columns and price_col in frame.columns:
        quantity = pd.to_numeric(frame[quantity_col], errors="coerce")
        price = pd.to_numeric(frame[price_col], errors="coerce")
        gross = quantity * price
        if discount_col and discount_col in frame.columns:
            discount = pd.to_numeric(frame[discount_col], errors="coerce")
            # Assumption: discount is a fraction (0–1) or percentage (1–100).
            discount = discount.fillna(0)
            fraction = discount.where(discount <= 1, discount / 100)
            valid_discount = discount.isna() | fraction.between(0, 1)
            frame["revenue"] = (gross * (1 - fraction)).where(valid_discount)
        else:
            frame["revenue"] = gross
    else:
        frame["revenue"] = pd.Series(pd.NA, index=frame.index, dtype="Float64")

    _add_step(steps, "Add order flags and derived columns", len(frame), len(frame), "Added validity flags, order_month, order_year, revenue, and delivery_days where source columns permit.")
    return CleaningResult(cleaned=frame.reset_index(drop=True), quarantined=quarantine.reset_index(drop=True), steps=steps)


def _write_cleaning_log(
    table_logs: Mapping[str, Sequence[Mapping[str, Union[str, int]]]],
    output_path: Union[str, Path],
    table_counts: Mapping[str, Tuple[int, int, int]],
) -> None:
    """Write a Markdown audit log with row counts before and after each step."""
    lines = [
        "# Cleaning log", "", "Source: `data/raw/`. Raw source files were not modified.", "",
        "## Rules and missing-value strategy", "",
        "- Exact duplicate rows: retain the first identical row.",
        "- Duplicate order lines: use `(order_id, order_item_id)` when available; otherwise `(order_id, product_id)`, retaining the first. The fallback assumes one product row per order.",
        "- Missing identifier keys: preserve rows in a matching `_quarantine.csv` file and exclude them from the cleaned output.",
        "- Other missing values: retain and add `has_missing_values` and `missing_fields`; missing quantity/price also sets `revenue_unavailable_flag`.",
        "- Date values that fail parsing become `NaT`, remain in the cleaned output, and are counted in this log.",
        "- Discount assumption for revenue: a value from 0 to 1 is a fraction; a value above 1 through 100 is a percentage. Missing discounts are treated as zero; out-of-range discounts produce null revenue. Freight is excluded unless documented in the source/business rules.",
        "- Text fields have whitespace normalized; status/payment/category/city/state casing is standardized where recognized. Category taxonomy variants are not semantically merged.",
        "", "## Table row counts", "", "| Table | Input rows | Clean rows | Quarantined rows |", "|---|---:|---:|---:|",
    ]
    if table_counts:
        lines.extend(f"| `{name}` | {counts[0]} | {counts[1]} | {counts[2]} |" for name, counts in table_counts.items())
    else:
        lines.append("| _No supported input tables found_ | 0 | 0 | 0 |")
    for table_name, steps in table_logs.items():
        lines.extend(["", f"## `{table_name}` steps", "", "| Step | Before | After | Removed | Detail |", "|---|---:|---:|---:|---|"])
        for step in steps:
            detail = str(step["detail"]).replace("|", "\\|")
            lines.append(f"| {step['step']} | {step['before']} | {step['after']} | {step['removed']} | {detail} |")
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")


def clean_all_tables(
    tables: Mapping[str, pd.DataFrame],
    column_mapping: Optional[Mapping[str, Optional[str]]] = None,
) -> Dict[str, CleaningResult]:
    """Clean all loaded source tables independently."""
    return {name: clean_table(frame, name, column_mapping) for name, frame in tables.items()}


def run_cleaning(
    raw_data_dir: Union[str, Path] = RAW_DATA_DIR,
    processed_data_dir: Union[str, Path] = PROCESSED_DATA_DIR,
    log_path: Union[str, Path] = REPORTS_DIR / "cleaning_log.md",
    column_mapping: Optional[Mapping[str, Optional[str]]] = None,
) -> Dict[str, CleaningResult]:
    """Load, clean, export tables and write an auditable cleaning log."""
    tables = load_all_data(raw_data_dir)
    results = clean_all_tables(tables, column_mapping)
    output_dir = Path(processed_data_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    table_counts: Dict[str, Tuple[int, int, int]] = {}
    table_logs: Dict[str, Sequence[Mapping[str, Union[str, int]]]] = {}
    for name, result in results.items():
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)
        result.cleaned.to_csv(output_dir / f"{safe_name}_cleaned.csv", index=False)
        if not result.quarantined.empty:
            result.quarantined.to_csv(output_dir / f"{safe_name}_quarantine.csv", index=False)
        input_rows = int(result.steps[0]["before"]) if result.steps else len(result.cleaned)
        table_counts[name] = (input_rows, len(result.cleaned), len(result.quarantined))
        table_logs[name] = result.steps
    _write_cleaning_log(table_logs, log_path, table_counts)
    return results


if __name__ == "__main__":
    cleaned_tables = run_cleaning()
    print(f"Cleaned {len(cleaned_tables)} table(s). See {PROCESSED_DATA_DIR} and {REPORTS_DIR / 'cleaning_log.md'}.")
