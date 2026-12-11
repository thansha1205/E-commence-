"""Project paths, business constants, and source-column mapping placeholders."""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Union


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
NOTEBOOKS_DIR = PROJECT_ROOT / "notebooks"
REPORTS_DIR = PROJECT_ROOT / "reports"

# Revenue KPIs include only valid orders, as defined in PROJECT_DETAILS.md.
INVALID_ORDER_STATUSES = ("cancelled", "returned", "failed")
VALID_ORDER_STATUSES = ()  # Empty means statuses not in INVALID_ORDER_STATUSES.

# Fill these values with the source dataset's column names when it is inspected.
COLUMN_MAPPING = {
    "order_id": None,
    "order_item_id": None,
    "customer_id": None,
    "order_date": None,
    "delivery_date": None,
    "order_status": None,
    "product_id": None,
    "product_name": None,
    "category": None,
    "quantity": None,
    "unit_price": None,
    "discount": None,
    "freight": None,
    "city": None,
    "state": None,
    "country": None,
}


def get_reference_date(max_order_date: Union[date, datetime]) -> date:
    """Return the RFM reference date: one day after the maximum order date."""
    return max_order_date.date() + timedelta(days=1) if isinstance(max_order_date, datetime) else max_order_date + timedelta(days=1)
