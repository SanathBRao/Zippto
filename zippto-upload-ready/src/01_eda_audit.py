"""Comprehensive exploratory data quality audit for Zippto Night Owl v1.1."""
import json
from pathlib import Path
import pandas as pd
import numpy as np

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

def main():
    orders = pd.read_csv(RAW / "orders.csv", dtype={"order_id": str, "customer_id": str, "store_id": str, "rider_id": str, "promo_code": str})
    customers = pd.read_csv(RAW / "customers.csv", dtype=str)
    stores = pd.read_csv(RAW / "stores.csv", dtype=str)
    riders = pd.read_csv(RAW / "riders.csv", dtype=str)
    exp = pd.read_csv(RAW / "experiment_assignment.csv", dtype=str)
    cost_rider = pd.read_csv(RAW / "cost_rider_by_hour.csv")
    with open(RAW / "cost_sheet.json") as f:
        cost_sheet = json.load(f)

    print("=== SHAPES ===")
    print(f"orders: {orders.shape}")
    print(f"customers: {customers.shape}, unique customer_id: {customers['customer_id'].nunique()}")
    print(f"stores: {stores.shape}, unique store_id: {stores['store_id'].nunique()}")
    print(f"riders: {riders.shape}, unique rider_id: {riders['rider_id'].nunique()}")
    print(f"experiment_assignment: {exp.shape}, unique customer_id: {exp['customer_id'].nunique()}")

    print("\n=== ORDERS COLUMNS & NULLS ===")
    print(orders.isna().sum())

    print("\n=== ORDERS DTYPES ===")
    print(orders.dtypes)

    print("\n=== STATUS VALUE COUNTS ===")
    print(orders["status"].value_counts(dropna=False))

    print("\n=== SOURCE_SYSTEM VALUE COUNTS ===")
    print(orders["source_system"].value_counts(dropna=False))

    print("\n=== SOURCE_SYSTEM vs CREATED_AT FORMAT ===")
    orders["has_T"] = orders["created_at"].astype(str).str.contains("T", na=False)
    orders["has_Z"] = orders["created_at"].astype(str).str.contains("Z", na=False)
    orders["has_plus"] = orders["created_at"].astype(str).str.contains(r"\+", na=False)
    print(orders.groupby(["source_system", "has_T", "has_Z", "has_plus"]).size())

    print("\n=== SAMPLE TIMESTAMPS BY SOURCE_SYSTEM ===")
    for ss, grp in orders.groupby("source_system"):
        print(f"  {ss}: {grp['created_at'].head(3).tolist()}")

    print("\n=== CITY RAW VALUE COUNTS ===")
    print(orders["city"].value_counts(dropna=False).to_string())

    print("\n=== IS_TEST VALUE COUNTS ===")
    print(orders["is_test"].value_counts(dropna=False))
    if orders["is_test"].dtype != bool:
        print("is_test raw string values:", orders["is_test"].astype(str).value_counts().to_dict())

    print("\n=== IS_TEST vs STATUS / GMV / CUSTOMER ===")
    test_rows = orders[orders["is_test"].astype(str).str.lower() == "true"]
    print("test_rows count:", len(test_rows))
    print(test_rows["status"].value_counts(dropna=False))
    print("test customer_id prefixes:", test_rows["customer_id"].str[:4].value_counts().head(10).to_dict())

    # Check suspicious customer_ids not in customers.csv
    missing_cust = orders[~orders["customer_id"].isin(customers["customer_id"])]
    print(f"\norders with customer_id not in customers.csv: {len(missing_cust)}")
    if len(missing_cust) > 0:
        print(missing_cust.head(5)[["order_id", "customer_id", "store_id", "status", "gmv", "is_test"]])
        print("missing_cust is_test:", missing_cust["is_test"].value_counts(dropna=False).to_dict())

    missing_store = orders[~orders["store_id"].isin(stores["store_id"])]
    print(f"orders with store_id not in stores.csv: {len(missing_store)}")
    missing_rider = orders[~orders["rider_id"].isin(riders["rider_id"])]
    print(f"orders with rider_id not in riders.csv: {len(missing_rider)}")

    print("\n=== DUPLICATE ANALYSIS ===")
    base_cols = [c for c in orders.columns if c not in ("has_T", "has_Z", "has_plus")]
    print(f"Total raw rows: {len(orders)}")
    print(f"Exact duplicate rows (all cols): {orders.duplicated(subset=base_cols, keep='first').sum()}")
    print(f"Unique order_id: {orders['order_id'].nunique()}")
    print(f"Duplicate (order_id, status) rows: {orders.duplicated(subset=['order_id', 'status'], keep='first').sum()}")

    # Inspect duplicate order_id where status differs vs same
    dup_oids = orders[orders.duplicated(subset=["order_id"], keep=False)]
    print(f"Total rows sharing an order_id: {len(dup_oids)}")
    status_combos = dup_oids.groupby("order_id")["status"].apply(lambda s: ",".join(sorted(s.astype(str)))).value_counts()
    print("Duplicate order_id status combos:")
    print(status_combos.head(20).to_string())

    # Check duplicate (order_id, status) that are NOT exact duplicates
    dup_os_all = orders[orders.duplicated(subset=["order_id", "status"], keep=False)]
    dup_os_extra = dup_os_all.duplicated(subset=["order_id", "status"], keep="first").sum()
    exact_dup_extra = orders.duplicated(subset=base_cols, keep="first").sum()
    print(f"dup (order_id, status) extra: {dup_os_extra}, exact dup extra: {exact_dup_extra}")
    if dup_os_extra != exact_dup_extra:
        # show examples where (order_id, status) matches but some column differs
        g = dup_os_all.groupby(["order_id", "status"])
        shown = 0
        for (oid, st), grp in g:
            if len(grp.drop_duplicates(subset=base_cols)) > 1:
                print(f"\nNon-exact dup for {oid}, {st}:")
                print(grp[base_cols].to_string())
                shown += 1
                if shown >= 5:
                    break

    print("\n=== GMV / DISCOUNT / DELIVERY FEE SUMMARY BY STATUS ===")
    print(orders.groupby("status")[["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]].describe().T.to_string())

    print("\n=== PROMO CODE VALUE COUNTS ===")
    print(orders["promo_code"].value_counts(dropna=False).to_string())

    print("\n=== EXPERIMENT ASSIGNMENT ===")
    print(exp["experiment_group"].value_counts(dropna=False))
    print(exp["assigned_at"].value_counts(dropna=False))

    print("\n=== CUSTOMERS CITIES ===")
    print(customers["city"].value_counts(dropna=False))

    print("\n=== STORES ===")
    print(stores.groupby(["city", "night_enabled"]).size())

    print("\n=== RIDERS ===")
    print(riders["city"].value_counts(dropna=False))

    print("\n=== COST SHEET ===")
    print(json.dumps(cost_sheet, indent=2))

if __name__ == "__main__":
    main()
