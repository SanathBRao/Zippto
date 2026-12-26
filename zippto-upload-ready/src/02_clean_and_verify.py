"""Deep verification of edge cases + canonical cleaning pipeline (creates DuckDB + parquet)."""
import json
from pathlib import Path
import pandas as pd
import numpy as np
import duckdb

BASE = Path(__file__).resolve().parent.parent
RAW = BASE / "data" / "raw"
CLEAN = BASE / "data" / "clean"
CLEAN.mkdir(parents=True, exist_ok=True)

CITY_MAP = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

def main():
    orders = pd.read_csv(
        RAW / "orders.csv",
        dtype={
            "order_id": str,
            "customer_id": str,
            "store_id": str,
            "rider_id": str,
            "city": str,
            "created_at": str,
            "source_system": str,
            "status": str,
            "promo_code": str,
        },
    )
    customers = pd.read_csv(RAW / "customers.csv", dtype=str)
    stores = pd.read_csv(RAW / "stores.csv", dtype=str)
    riders = pd.read_csv(RAW / "riders.csv", dtype=str)
    exp = pd.read_csv(RAW / "experiment_assignment.csv", dtype=str)
    cost_rider = pd.read_csv(RAW / "cost_rider_by_hour.csv")
    with open(RAW / "cost_sheet.json") as f:
        cost_sheet = json.load(f)

    raw_rows = len(orders)
    utc_raw_rows = int((orders["source_system"] == "legacy_pos").sum())
    utc_z_rows = int(orders["created_at"].str.endswith("Z").sum())
    print(f"Raw rows: {raw_rows:,}")
    print(f"UTC raw rows (source_system=='legacy_pos'): {utc_raw_rows:,}")
    print(f"UTC raw rows (created_at endswith 'Z'): {utc_z_rows:,}")

    # 1. Clean city
    orders["city_raw"] = orders["city"]
    orders["city_clean"] = orders["city"].str.strip().str.lower().map(CITY_MAP)
    unmapped = orders["city_clean"].isna().sum()
    city_spelling_fixed = int((orders["city_raw"] != orders["city_clean"]).sum())
    print(f"Unmapped cities: {unmapped}")
    print(f"Rows with non-canonical city spelling/whitespace: {city_spelling_fixed:,}")

    # 2. Convert timestamps to IST (naive timestamp representing IST wall-clock time)
    # legacy_pos is UTC ('...Z'); app is already IST ('YYYY-MM-DD HH:MM:SS')
    is_utc = orders["source_system"] == "legacy_pos"
    ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
    ts_ist.loc[is_utc] = (
        pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True)
        .dt.tz_convert("Asia/Kolkata")
        .dt.tz_localize(None)
    )
    ts_ist.loc[~is_utc] = pd.to_datetime(orders.loc[~is_utc, "created_at"])
    orders["created_at_ist"] = ts_ist
    print(f"Null parsed timestamps: {orders['created_at_ist'].isna().sum()}")
    print(f"Min IST: {orders['created_at_ist'].min()} | Max IST: {orders['created_at_ist'].max()}")

    # Check if any order shifts between night/day or across launch boundary after UTC->IST conversion
    raw_hour_naive = pd.to_datetime(orders.loc[is_utc, "created_at"].str.replace("Z", "", regex=False).str.replace("T", " ", regex=False)).dt.hour
    ist_hour_utc = orders.loc[is_utc, "created_at_ist"].dt.hour
    shifted_night_day = int(((raw_hour_naive < 4) != (ist_hour_utc < 4)).sum())
    print(f"UTC rows that flip between Night (00-04) and Day when converted to IST: {shifted_night_day:,}")

    # 3. Verify duplicate (order_id, status) rows are truly identical after canonicalizing city + IST
    canonical_cols = [
        "order_id", "customer_id", "store_id", "rider_id", "city_clean",
        "created_at_ist", "status", "gmv", "discount", "delivery_fee",
        "promo_code", "promised_minutes", "delivered_minutes", "is_test"
    ]
    n_dup_os = int(orders.duplicated(subset=["order_id", "status"], keep="first").sum())
    n_dup_canon = int(orders.duplicated(subset=canonical_cols, keep="first").sum())
    print(f"Duplicates on (order_id, status): {n_dup_os:,}")
    print(f"Duplicates on all canonical cols (incl. city_clean + created_at_ist): {n_dup_canon:,}")
    if n_dup_os != n_dup_canon:
        dup_mask = orders.duplicated(subset=["order_id", "status"], keep=False)
        for (oid, st), grp in orders[dup_mask].groupby(["order_id", "status"]):
            if len(grp.drop_duplicates(subset=canonical_cols)) > 1:
                print("DIFF EXAMPLE:", oid, st)
                print(grp[canonical_cols + ["source_system", "city_raw"]])
                break

    # Deduplicate (order_id, status) keeping first (deterministic: prefer 'app' or canonical order)
    # Sort so 'app' comes before 'legacy_pos' (same canonical values either way)
    orders_sorted = orders.sort_values(["order_id", "status", "source_system"]).reset_index(drop=True)
    orders_dedup = orders_sorted.drop_duplicates(subset=["order_id", "status"], keep="first").copy()
    print(f"After dedup: {len(orders_dedup):,} (removed {raw_rows - len(orders_dedup):,})")

    # 4. Check test orders (and hidden test orders with gmv == 1.0 or C_TEST prefix)
    non_test_low_gmv = orders_dedup[(~orders_dedup["is_test"]) & (orders_dedup["gmv"].abs() <= 5.0)]
    print(f"Non-test rows with |gmv| <= 5.0: {len(non_test_low_gmv)}")
    test_after_dedup = int(orders_dedup["is_test"].sum())
    print(f"Test rows after dedup: {test_after_dedup:,} (raw test rows: {int(orders['is_test'].sum()):,})")
    orders_no_test = orders_dedup[~orders_dedup["is_test"]].copy()

    # Check city mismatch vs stores.csv
    st_map = stores.set_index("store_id")["city"].to_dict()
    city_vs_store_mismatch = int((orders_no_test["city_clean"] != orders_no_test["store_id"].map(st_map)).sum())
    print(f"City mismatch vs stores.csv: {city_vs_store_mismatch}")

    # 5. Split statuses
    print("\nStatus counts after dedup + removing test orders:")
    print(orders_no_test["status"].value_counts())

    delivered = orders_no_test[orders_no_test["status"] == "DELIVERED"].copy()
    refunded = orders_no_test[orders_no_test["status"] == "REFUNDED"].copy()
    cancelled = orders_no_test[orders_no_test["status"] == "CANCELLED"].copy()

    # Verify refund linkage (REFUNDED order_ids carry a '-R' suffix)
    refunded["parent_order_id"] = refunded["order_id"].str.replace(r"-R$", "", regex=True)
    ref_in_deliv = refunded["parent_order_id"].isin(delivered["order_id"]).sum()
    ref_in_canc = refunded["parent_order_id"].isin(cancelled["order_id"]).sum()
    ref_orphan = len(refunded) - ref_in_deliv - ref_in_canc
    print(f"\nRefunds (after stripping '-R') linked to DELIVERED: {ref_in_deliv:,} | CANCELLED: {ref_in_canc:,} | Orphan: {ref_orphan:,}")

    # Check duplicate refund rows per parent_order_id
    print(f"Unique parent_order_id in refunded: {refunded['parent_order_id'].nunique():,} vs rows: {len(refunded):,}")

    # Aggregate refunds by parent_order_id
    refund_agg = (
        refunded.groupby("parent_order_id", as_index=False)
        .agg(refund_gmv_neg=("gmv", "sum"))
        .rename(columns={"parent_order_id": "order_id"})
    )
    refund_agg["refund_gmv"] = -refund_agg["refund_gmv_neg"]

    # Join onto delivered orders
    delivered = delivered.merge(refund_agg[["order_id", "refund_gmv"]], on="order_id", how="left")
    delivered["refund_gmv"] = delivered["refund_gmv"].fillna(0.0)
    delivered["has_refund"] = delivered["refund_gmv"] > 0

    # Check if refund_gmv ever exceeds gmv
    over_refund = int((delivered["refund_gmv"] > delivered["gmv"] + 0.01).sum())
    print(f"Delivered orders where refund_gmv > gmv: {over_refund}")
    print(f"Total refund_gmv attached to delivered orders: INR {delivered['refund_gmv'].sum():,.2f}")

    # Time features
    launch_ts = pd.Timestamp("2026-09-28 00:00:00")
    dataset_start = pd.Timestamp("2026-08-03 00:00:00")
    delivered["order_date_ist"] = delivered["created_at_ist"].dt.normalize()
    delivered["hour_ist"] = delivered["created_at_ist"].dt.hour
    delivered["is_night"] = delivered["hour_ist"] < 4
    delivered["day_part"] = np.where(delivered["is_night"], "Night", "Day")
    delivered["since_launch"] = delivered["created_at_ist"] >= launch_ts
    delivered["week_num"] = ((delivered["order_date_ist"] - dataset_start).dt.days // 7) + 1
    delivered["is_on_time"] = delivered["delivered_minutes"] <= delivered["promised_minutes"]

    # Hour bands for unit economics
    def hour_band(h):
        if 0 <= h < 4:
            return "00-04 (Night)"
        elif 4 <= h < 6:
            return "04-06 (Early)"
        elif 6 <= h < 22:
            return "06-22 (Day)"
        else:
            return "22-24 (Late Eve)"

    delivered["hour_band"] = delivered["hour_ist"].apply(hour_band)

    # Check week counts and date range
    print("\n=== WEEK DISTRIBUTION (DELIVERED) ===")
    wk_summary = delivered.groupby(["week_num", "since_launch"]).agg(
        min_date=("order_date_ist", "min"),
        max_date=("order_date_ist", "max"),
        orders=("order_id", "count"),
        night_orders=("is_night", "sum"),
    )
    print(wk_summary.to_string())

    # Check night orders before launch
    pre_launch_night = int(((~delivered["since_launch"]) & delivered["is_night"]).sum())
    print(f"\nNight orders BEFORE launch (2026-09-28): {pre_launch_night}")

    # Check stores ordering at night since launch
    sl_night = delivered[delivered["since_launch"] & delivered["is_night"]]
    st_night = sl_night.merge(stores, on="store_id", suffixes=("", "_store"))
    print("Night orders since launch by store night_enabled flag:")
    print(st_night["night_enabled"].value_counts(dropna=False))

    # Check number of distinct dates since launch
    n_nights_orders = sl_night["order_date_ist"].nunique()
    min_sl_date = delivered.loc[delivered["since_launch"], "order_date_ist"].min()
    max_sl_date = delivered.loc[delivered["since_launch"], "order_date_ist"].max()
    n_nights_calendar = (max_sl_date - min_sl_date).days + 1
    n_night_stores = int((stores["night_enabled"] == "True").sum())
    print(f"Since launch calendar range: {min_sl_date.date()} to {max_sl_date.date()} ({n_nights_calendar} nights, {n_nights_orders} with >=1 order)")
    print(f"Night-enabled stores: {n_night_stores}, total store-nights: {n_nights_calendar * n_night_stores}")

    # Check store-nights with 0 orders!
    night_stores = stores[stores["night_enabled"] == "True"][["store_id", "city"]].copy()
    all_nights = pd.date_range(min_sl_date, max_sl_date, freq="D")
    store_nights = (
        night_stores.assign(key=1)
        .merge(pd.DataFrame({"order_date_ist": all_nights, "key": 1}), on="key")
        .drop(columns=["key"])
    )
    sn_orders = sl_night.groupby(["store_id", "order_date_ist"]).size().rename("night_order_count").reset_index()
    store_nights = store_nights.merge(sn_orders, on=["store_id", "order_date_ist"], how="left")
    store_nights["night_order_count"] = store_nights["night_order_count"].fillna(0).astype(int)
    zero_sn = int((store_nights["night_order_count"] == 0).sum())
    print(f"Store-nights with 0 orders: {zero_sn} / {len(store_nights)}")
    if zero_sn > 0:
        print(store_nights[store_nights["night_order_count"] == 0].groupby("city").size())

    # Check delivery_fee by experiment group for night orders since launch
    delivered = delivered.merge(exp[["customer_id", "experiment_group", "assigned_at"]], on="customer_id", how="left")
    delivered = delivered.merge(cost_rider, left_on="hour_ist", right_on="hour", how="left").drop(columns=["hour"])
    delivered = delivered.merge(stores[["store_id", "night_enabled"]], on="store_id", how="left")

    print("\n=== DELIVERY FEE CHECK (SINCE LAUNCH NIGHT vs DAY BY EXPERIMENT GROUP) ===")
    print(delivered[delivered["since_launch"]].groupby(["day_part", "experiment_group"])["delivery_fee"].describe()[["count", "mean", "min", "max"]])

    print("\n=== PROMO CODE CHECK (NIGHT vs DAY) ===")
    print(delivered[delivered["since_launch"]].groupby(["day_part", "promo_code"], dropna=False).size())

    # Merge customers signup_date
    delivered = delivered.merge(customers[["customer_id", "signup_date"]], on="customer_id", how="left")

    # Save clean tables to DuckDB + parquet
    orders_clean_all = orders_no_test.copy()
    orders_clean_all["hour_ist"] = orders_clean_all["created_at_ist"].dt.hour
    orders_clean_all["order_date_ist"] = orders_clean_all["created_at_ist"].dt.normalize()
    orders_clean_all["is_night"] = orders_clean_all["hour_ist"] < 4
    orders_clean_all["since_launch"] = orders_clean_all["created_at_ist"] >= launch_ts

    delivered.to_parquet(CLEAN / "delivered_orders.parquet", index=False)
    orders_clean_all.to_parquet(CLEAN / "orders_clean_all_statuses.parquet", index=False)
    store_nights.to_parquet(CLEAN / "store_nights.parquet", index=False)

    # Create DuckDB database with raw + clean tables
    db_path = CLEAN / "zippto.duckdb"
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    con.execute(f"CREATE TABLE raw_orders AS SELECT * FROM read_csv_auto('{str(RAW / 'orders.csv').replace(chr(92), '/')}', all_varchar=false, sample_size=-1)")
    con.register("delivered_df", delivered)
    con.execute("CREATE TABLE delivered_orders AS SELECT * FROM delivered_df")
    con.register("orders_all_df", orders_clean_all)
    con.execute("CREATE TABLE orders_clean_all AS SELECT * FROM orders_all_df")
    con.register("store_nights_df", store_nights)
    con.execute("CREATE TABLE store_nights AS SELECT * FROM store_nights_df")
    con.execute(f"CREATE TABLE customers AS SELECT * FROM read_csv_auto('{str(RAW / 'customers.csv').replace(chr(92), '/')}')")
    con.execute(f"CREATE TABLE stores AS SELECT * FROM read_csv_auto('{str(RAW / 'stores.csv').replace(chr(92), '/')}')")
    con.execute(f"CREATE TABLE riders AS SELECT * FROM read_csv_auto('{str(RAW / 'riders.csv').replace(chr(92), '/')}')")
    con.execute(f"CREATE TABLE experiment_assignment AS SELECT * FROM read_csv_auto('{str(RAW / 'experiment_assignment.csv').replace(chr(92), '/')}')")
    con.execute(f"CREATE TABLE cost_rider_by_hour AS SELECT * FROM read_csv_auto('{str(RAW / 'cost_rider_by_hour.csv').replace(chr(92), '/')}')")
    con.close()

    # Save audit summary JSON
    audit_summary = {
        "raw_rows": raw_rows,
        "utc_raw_rows": utc_raw_rows,
        "utc_z_rows": utc_z_rows,
        "ist_raw_rows": raw_rows - utc_raw_rows,
        "shifted_night_day_utc_rows": shifted_night_day,
        "city_spelling_fixed_rows": city_spelling_fixed,
        "exact_duplicate_rows": int(orders.duplicated(subset=[c for c in orders.columns if c not in ("city_raw", "city_clean", "created_at_ist")], keep="first").sum()),
        "duplicates_removed_order_id_status": n_dup_os,
        "test_rows_raw": int(orders["is_test"].sum()),
        "test_rows_after_dedup": test_after_dedup,
        "cancelled_rows_after_dedup_no_test": len(cancelled),
        "refunded_rows_after_dedup_no_test": len(refunded),
        "delivered_orders_clean": len(delivered),
        "night_enabled_stores": n_night_stores,
        "nights_since_launch": n_nights_calendar,
        "total_store_nights": len(store_nights),
        "zero_order_store_nights": zero_sn,
        "cost_sheet": cost_sheet,
    }
    with open(BASE / "outputs" / "audit_summary.json", "w") as f:
        json.dump(audit_summary, f, indent=2)

    print("\nSaved DuckDB to:", db_path)
    print("Audit summary written to outputs/audit_summary.json")

if __name__ == "__main__":
    main()
