"""Market basket analysis using mlxtend Apriori and association rules."""

from typing import Dict, Optional, Tuple

import pandas as pd
from mlxtend.frequent_patterns import apriori, association_rules


INVALID_ORDER_STATUSES = {"cancelled", "canceled", "cancel", "returned", "return", "failed"}
ORDER_COLUMNS = ("order_id", "orderid", "invoice_id", "transaction_id")
PRODUCT_ID_COLUMNS = ("product_id", "sku", "item_id", "productid")
PRODUCT_NAME_COLUMNS = ("product_name", "product", "item_name", "product_title")
MIN_MULTI_ITEM_ORDERS_FOR_INSIGHT = 20


def _valid_rows(data: pd.DataFrame) -> Tuple[pd.DataFrame, str, str, Optional[Dict[str, str]]]:
    order_col = next((column for column in ORDER_COLUMNS if column in data.columns), None)
    product_col = next((column for column in PRODUCT_ID_COLUMNS if column in data.columns), None)
    product_name_col = next((column for column in PRODUCT_NAME_COLUMNS if column in data.columns), None)
    item_col = product_col or product_name_col
    if order_col is None or item_col is None:
        raise ValueError("Basket analysis requires an order ID and product ID or product name column.")
    if "is_valid_order" in data.columns:
        flag = data["is_valid_order"]
        mask = flag.fillna(False) if pd.api.types.is_bool_dtype(flag) else flag.astype("string").str.strip().str.casefold().isin({"true", "1", "yes", "y"})
    elif "order_status" in data.columns:
        status = data["order_status"].astype("string").str.strip().str.casefold()
        mask = status.notna() & ~status.isin(INVALID_ORDER_STATUSES)
    else:
        raise ValueError("DataFrame must contain 'is_valid_order' or 'order_status'.")
    frame = data.loc[mask & data[order_col].notna() & data[item_col].notna()].copy()
    frame["_basket_order"] = frame[order_col].astype("string").str.strip()
    frame["_basket_item"] = frame[item_col].astype("string").str.strip()
    frame = frame.loc[frame["_basket_order"].ne("") & frame["_basket_item"].ne("")]
    name_map = None
    if product_col and product_name_col:
        name_map = (frame.groupby("_basket_item")[product_name_col]
                    .agg(lambda values: values.dropna().astype(str).str.strip().loc[lambda s: s.ne("")].iloc[0] if values.dropna().astype(str).str.strip().ne("").any() else "")
                    .to_dict())
    return frame, "_basket_order", "_basket_item", name_map


def build_basket_matrix(data: pd.DataFrame) -> pd.DataFrame:
    """Build a binary order-by-product matrix from valid orders with >=2 items.

    Repeated product lines within an order collapse to one basket item. Orders
    with only one distinct product are excluded from the returned matrix.
    """
    frame, order_col, item_col, _ = _valid_rows(data)
    if frame.empty:
        return pd.DataFrame(dtype=bool)
    pairs = frame[[order_col, item_col]].drop_duplicates()
    item_counts = pairs.groupby(order_col)[item_col].nunique()
    eligible = pairs.loc[pairs[order_col].isin(item_counts[item_counts >= 2].index)]
    if eligible.empty:
        return pd.DataFrame(dtype=bool)
    matrix = pd.crosstab(eligible[order_col], eligible[item_col]).gt(0)
    matrix.index.name = "order_id"
    matrix.columns.name = "product"
    return matrix.astype(bool)


def _support_threshold(transaction_count: int) -> float:
    """Use a sparse-data floor of 0.5%, while requiring at least 3 baskets."""
    if transaction_count <= 0:
        return 1.0
    return min(1.0, max(0.005, 3 / transaction_count))


def association_rule_results(data: pd.DataFrame, min_support: Optional[float] = None,
                             min_confidence: float = 0.1) -> Dict[str, object]:
    """Run Apriori and return lift-ranked rules with support and confidence.

    Default support is max(0.5%, 3 / eligible baskets): the 0.5% floor keeps
    sparse associations discoverable, while the 3-basket floor filters rules
    supported by only one or two purchases. With fewer than 20 eligible
    baskets, results are still calculated but explicitly flagged as exploratory.
    """
    if min_support is not None and not 0 < min_support <= 1:
        raise ValueError("min_support must be greater than 0 and at most 1.")
    if not 0 <= min_confidence <= 1:
        raise ValueError("min_confidence must be between 0 and 1.")
    matrix = build_basket_matrix(data)
    threshold = min_support if min_support is not None else _support_threshold(len(matrix))
    frame, _, item_col, name_map = _valid_rows(data)
    name_col = next((c for c in PRODUCT_NAME_COLUMNS if c in frame.columns), None)
    if name_map is None and name_col:
        name_map = frame.groupby(item_col)[name_col].first().fillna("").astype(str).to_dict()
    if matrix.empty or matrix.shape[1] < 2:
        rules = pd.DataFrame(columns=["antecedents", "consequents", "support", "confidence", "lift", "antecedent_label", "consequent_label"])
    else:
        frequent = apriori(matrix, min_support=threshold, use_colnames=True, max_len=3)
        if frequent.empty:
            rules = pd.DataFrame(columns=["antecedents", "consequents", "support", "confidence", "lift", "antecedent_label", "consequent_label"])
        else:
            try:
                rules = association_rules(frequent, metric="confidence", min_threshold=min_confidence, num_itemsets=len(matrix))
            except TypeError:
                # Compatibility with mlxtend releases before num_itemsets was added.
                rules = association_rules(frequent, metric="confidence", min_threshold=min_confidence)
            if not rules.empty:
                rules = rules.sort_values(["lift", "confidence", "support"], ascending=[False, False, False], kind="stable").reset_index(drop=True)
                rules["antecedent_label"] = rules["antecedents"].map(lambda items: ", ".join(_label(item, name_map) for item in sorted(items)))
                rules["consequent_label"] = rules["consequents"].map(lambda items: ", ".join(_label(item, name_map) for item in sorted(items)))
            else:
                rules["antecedent_label"] = pd.Series(dtype="string")
                rules["consequent_label"] = pd.Series(dtype="string")
    warning = None
    if len(matrix) < MIN_MULTI_ITEM_ORDERS_FOR_INSIGHT:
        warning = f"Only {len(matrix)} valid multi-item orders are available; association results are too sparse for meaningful conclusions and should be treated as exploratory."
    return {"basket_matrix": matrix, "frequent_itemsets": frequent if not matrix.empty and matrix.shape[1] >= 2 else pd.DataFrame(),
            "rules": rules, "min_support": threshold, "min_confidence": min_confidence,
            "multi_item_orders": len(matrix), "warning": warning, "name_map": name_map or {}}


def _label(product: str, name_map: Optional[dict]) -> str:
    name = (name_map or {}).get(product)
    return f"{name} ({product})" if name and str(name) != str(product) else str(product)


def product_options(results: Dict[str, object]) -> Dict[str, str]:
    """Map display labels to basket product IDs/names for a product picker."""
    matrix = results["basket_matrix"]
    name_map = results.get("name_map", {})
    return {_label(str(product), name_map): str(product) for product in matrix.columns}


def associated_products(results: Dict[str, object], product: str, n: int = 10) -> pd.DataFrame:
    """Return top products associated with a selected product, ranked by lift."""
    if n < 1:
        raise ValueError("n must be at least 1.")
    rules = results["rules"]
    if rules.empty:
        return pd.DataFrame(columns=["product", "support", "confidence", "lift", "direction"])
    matched = []
    for _, rule in rules.iterrows():
        if product in rule["antecedents"] and len(rule["antecedents"]) == 1:
            for item in rule["consequents"]:
                matched.append({"product": item, "support": rule["support"], "confidence": rule["confidence"], "lift": rule["lift"], "direction": "Selected product → associated product"})
        if product in rule["consequents"] and len(rule["consequents"]) == 1:
            for item in rule["antecedents"]:
                matched.append({"product": item, "support": rule["support"], "confidence": rule["confidence"], "lift": rule["lift"], "direction": "Associated product → selected product"})
    if not matched:
        return pd.DataFrame(columns=["product", "product_label", "support", "confidence", "lift", "direction"])
    out = pd.DataFrame(matched).sort_values(["lift", "confidence", "support"], ascending=False, kind="stable")
    out = out.drop_duplicates("product").head(n).reset_index(drop=True)
    out["product_label"] = out["product"].map(lambda item: _label(str(item), results.get("name_map")))
    return out[["product", "product_label", "support", "confidence", "lift", "direction"]]
