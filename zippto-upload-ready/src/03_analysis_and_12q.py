"""Run all 12 business questions via DuckDB SQL, Unit Economics (M2), Experiment Readout (M4), and Bonus analyses."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import duckdb
from scipy import stats

BASE = Path(__file__).resolve().parent.parent
DB_PATH = BASE / "data" / "clean" / "zippto.duckdb"
OUT = BASE / "outputs"
OUT.mkdir(parents=True, exist_ok=True)
SQL_DIR = BASE / "sql"
SQL_DIR.mkdir(parents=True, exist_ok=True)

QUERIES_12 = {
    "Q1": {
        "question": "How many delivered orders are there after cleaning (all 16 weeks)?",
        "sql": """SELECT COUNT(*) AS delivered_orders_all_16w
FROM delivered_orders;""",
    },
    "Q2": {
        "question": "What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.",
        "sql": """SELECT
    RANK() OVER (ORDER BY SUM(gmv - refund_gmv) DESC) AS city_rank,
    city_clean AS city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS total_refunds,
    ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY city_clean
ORDER BY net_gmv DESC;""",
    },
    "Q3": {
        "question": "What share of orders since launch are night orders (%)?",
        "sql": """SELECT
    COUNT(*) AS total_orders_since_launch,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM delivered_orders
WHERE since_launch = TRUE;""",
    },
    "Q4": {
        "question": "What is the average order value (GMV) of night orders and of day orders since launch?",
        "sql": """SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(MEDIAN(gmv), 2) AS median_gmv
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;""",
    },
    "Q5": {
        "question": "What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?",
        "sql": """SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;""",
    },
    "Q6": {
        "question": "What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?",
        "sql": """WITH store_night_cost AS (
    SELECT
        COUNT(*) AS total_store_nights,
        COUNT(*) * 2300.0 AS total_night_store_cost
    FROM store_nights
),
order_econ AS (
    SELECT
        day_part,
        COUNT(*) AS orders,
        SUM(gmv) AS gross_gmv,
        SUM(discount) AS total_discount,
        SUM(delivery_fee) AS total_delivery_fee,
        SUM(0.22 * (gmv - discount) + delivery_fee) AS net_revenue,
        SUM(rider_cost_per_order) AS total_rider_cost,
        SUM(7.0) AS total_packaging_cost
    FROM delivered_orders
    WHERE since_launch = TRUE
    GROUP BY day_part
)
SELECT
    o.day_part,
    o.orders,
    ROUND(o.net_revenue / o.orders, 2) AS net_rev_per_order,
    ROUND(o.total_rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.total_packaging_cost / o.orders, 2) AS packaging_per_order,
    ROUND(CASE WHEN o.day_part = 'Night' THEN s.total_night_store_cost / o.orders ELSE 0.0 END, 2) AS night_store_cost_per_order,
    ROUND(
        (o.net_revenue - o.total_rider_cost - o.total_packaging_cost
         - CASE WHEN o.day_part = 'Night' THEN s.total_night_store_cost ELSE 0.0 END) / o.orders,
        2
    ) AS contribution_margin_per_order,
    ROUND(
        o.net_revenue - o.total_rider_cost - o.total_packaging_cost
        - CASE WHEN o.day_part = 'Night' THEN s.total_night_store_cost ELSE 0.0 END,
        2
    ) AS total_contribution_margin
FROM order_econ o
CROSS JOIN store_night_cost s
ORDER BY o.day_part DESC;""",
    },
    "Q7": {
        "question": "Which city has the most negative contribution margin per night order?",
        "sql": """WITH city_store_nights AS (
    SELECT city AS city_clean, COUNT(*) * 2300.0 AS night_store_cost
    FROM store_nights
    GROUP BY city
),
city_night AS (
    SELECT
        city_clean,
        COUNT(*) AS night_orders,
        SUM(0.22 * (gmv - discount) + delivery_fee) AS net_revenue,
        SUM(rider_cost_per_order) AS rider_cost,
        SUM(7.0) AS packaging_cost
    FROM delivered_orders
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY city_clean
)
SELECT
    c.city_clean AS city,
    c.night_orders,
    ROUND(c.net_revenue / c.night_orders, 2) AS net_rev_per_order,
    ROUND(c.rider_cost / c.night_orders, 2) AS rider_cost_per_order,
    ROUND(c.packaging_cost / c.night_orders, 2) AS packaging_per_order,
    ROUND(s.night_store_cost / c.night_orders, 2) AS store_cost_per_order,
    ROUND((c.net_revenue - c.rider_cost - c.packaging_cost - s.night_store_cost) / c.night_orders, 2) AS cm_per_night_order,
    ROUND(c.net_revenue - c.rider_cost - c.packaging_cost - s.night_store_cost, 2) AS total_night_cm
FROM city_night c
JOIN city_store_nights s USING (city_clean)
ORDER BY cm_per_night_order ASC;""",
    },
    "Q8": {
        "question": "What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?",
        "sql": """WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM delivered_orders
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;""",
    },
    "Q9": {
        "question": "What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?",
        "sql": """SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct,
    ROUND(100.0 * AVG(CASE WHEN has_refund THEN 1.0 ELSE 0.0 END), 2) AS order_refund_incidence_pct
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;""",
    },
    "Q10": {
        "question": "How many duplicate order rows did you remove?",
        "sql": """WITH raw_ranked AS (
    SELECT
        order_id,
        status,
        ROW_NUMBER() OVER (PARTITION BY order_id, status ORDER BY source_system) AS rn
    FROM raw_orders
)
SELECT
    COUNT(*) AS raw_rows,
    SUM(CASE WHEN rn > 1 THEN 1 ELSE 0 END) AS duplicate_rows_removed
FROM raw_ranked;""",
    },
    "Q11": {
        "question": "How many raw rows have timestamps stamped in UTC?",
        "sql": """SELECT
    COUNT(*) AS utc_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_rows,
    SUM(CASE WHEN CAST(created_at AS VARCHAR) LIKE '%Z' THEN 1 ELSE 0 END) AS ends_with_z_rows
FROM raw_orders
WHERE source_system = 'legacy_pos';""",
    },
    "Q12": {
        "question": "Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?",
        "sql": """WITH user_night AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COALESCE(o.night_orders, 0) AS night_orders
    FROM experiment_assignment e
    LEFT JOIN (
        SELECT customer_id, COUNT(*) AS night_orders
        FROM delivered_orders
        WHERE since_launch = TRUE AND is_night = TRUE
        GROUP BY customer_id
    ) o ON e.customer_id = o.customer_id
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders) AS night_orders_per_user
    FROM user_night
    GROUP BY experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(
        100.0 * (night_orders_per_user - MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER ())
        / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER (),
        2
    ) AS pct_lift_vs_control
FROM grp
ORDER BY experiment_group DESC;""",
    },
}


def run_12_questions(con):
    print("\n================ THE 12 BUSINESS QUESTIONS ================\n")
    results = {}
    sql_dump = []
    for qid, item in QUERIES_12.items():
        df = con.execute(item["sql"]).fetchdf()
        print(f"--- {qid}: {item['question']} ---")
        print(df.to_string(index=False))
        print()
        results[qid] = {
            "question": item["question"],
            "sql": item["sql"],
            "rows": df.to_dict(orient="records"),
        }
        sql_dump.append(f"-- {qid}: {item['question']}\n{item['sql']}\n")

    with open(OUT / "answers_12q.json", "w") as f:
        json.dump(results, f, indent=2, default=str)
    with open(SQL_DIR / "answer_table.sql", "w") as f:
        f.write("-- Zippto Night Owl: 12 Business Questions (DuckDB SQL)\n\n" + "\n".join(sql_dump))
    return results


def unit_economics(con):
    print("\n================ M2 UNIT ECONOMICS ================\n")
    # By hour band (since launch)
    hb = con.execute("""
        WITH sn AS (SELECT COUNT(*) * 2300.0 AS total_night_store_cost FROM store_nights)
        SELECT
            d.hour_band,
            COUNT(*) AS orders,
            ROUND(AVG(d.gmv), 2) AS aov_gmv,
            ROUND(AVG(d.discount), 2) AS avg_discount,
            ROUND(AVG(d.delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee), 2) AS net_rev_per_order,
            ROUND(AVG(d.rider_cost_per_order), 2) AS rider_cost_per_order,
            ROUND(AVG(7.0), 2) AS packaging_per_order,
            ROUND(CASE WHEN d.hour_band = '00-04 (Night)' THEN MAX(sn.total_night_store_cost) / COUNT(*) ELSE 0.0 END, 2) AS store_cost_per_order,
            ROUND(
                AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0)
                - CASE WHEN d.hour_band = '00-04 (Night)' THEN MAX(sn.total_night_store_cost) / COUNT(*) ELSE 0.0 END,
                2
            ) AS cm_per_order,
            ROUND(AVG(0.22 * d.refund_gmv), 2) AS refund_margin_loss_per_order,
            ROUND(
                AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0 - 0.22 * d.refund_gmv)
                - CASE WHEN d.hour_band = '00-04 (Night)' THEN MAX(sn.total_night_store_cost) / COUNT(*) ELSE 0.0 END,
                2
            ) AS cm_per_order_incl_refund_gm
        FROM delivered_orders d
        CROSS JOIN sn
        WHERE d.since_launch = TRUE
        GROUP BY d.hour_band
        ORDER BY d.hour_band;
    """).fetchdf()
    print("--- By Hour Band (Since Launch) ---")
    print(hb.to_string(index=False))

    # By city and day_part
    city_dp = con.execute("""
        WITH csn AS (
            SELECT city AS city_clean, COUNT(*) * 2300.0 AS night_store_cost
            FROM store_nights GROUP BY city
        )
        SELECT
            d.city_clean AS city,
            d.day_part,
            COUNT(*) AS orders,
            ROUND(AVG(d.gmv), 2) AS aov_gmv,
            ROUND(AVG(d.discount), 2) AS avg_discount,
            ROUND(AVG(d.delivery_fee), 2) AS avg_delivery_fee,
            ROUND(AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee), 2) AS net_rev_per_order,
            ROUND(AVG(d.rider_cost_per_order), 2) AS rider_cost_per_order,
            ROUND(7.0, 2) AS packaging_per_order,
            ROUND(CASE WHEN d.day_part = 'Night' THEN MAX(csn.night_store_cost) / COUNT(*) ELSE 0.0 END, 2) AS store_cost_per_order,
            ROUND(
                AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0)
                - CASE WHEN d.day_part = 'Night' THEN MAX(csn.night_store_cost) / COUNT(*) ELSE 0.0 END,
                2
            ) AS cm_per_order,
            ROUND(
                (SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0)
                 - CASE WHEN d.day_part = 'Night' THEN MAX(csn.night_store_cost) ELSE 0.0 END),
                2
            ) AS total_cm,
            ROUND(100.0 * SUM(d.refund_gmv) / SUM(d.gmv), 2) AS refund_rate_pct,
            ROUND(100.0 * AVG(CASE WHEN d.delivered_minutes <= d.promised_minutes THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
        FROM delivered_orders d
        JOIN csn USING (city_clean)
        WHERE d.since_launch = TRUE
        GROUP BY d.city_clean, d.day_part
        ORDER BY d.day_part DESC, cm_per_order ASC;
    """).fetchdf()
    print("\n--- By City x Day/Night (Since Launch) ---")
    print(city_dp.to_string(index=False))

    # Weekly night economics
    wk_night = con.execute("""
        WITH wsn AS (
            SELECT
                (DATE_DIFF('day', DATE '2026-08-03', CAST(order_date_ist AS DATE)) // 7) + 1 AS week_num,
                COUNT(*) * 2300.0 AS night_store_cost
            FROM store_nights
            GROUP BY 1
        )
        SELECT
            d.week_num,
            COUNT(*) AS night_orders,
            ROUND(AVG(d.gmv), 2) AS aov_gmv,
            ROUND(AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee), 2) AS net_rev_per_order,
            ROUND(MAX(wsn.night_store_cost) / COUNT(*), 2) AS store_cost_per_order,
            ROUND(
                AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0)
                - MAX(wsn.night_store_cost) / COUNT(*),
                2
            ) AS cm_per_order,
            ROUND(
                SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0)
                - MAX(wsn.night_store_cost),
                2
            ) AS total_cm
        FROM delivered_orders d
        JOIN wsn USING (week_num)
        WHERE d.since_launch = TRUE AND d.is_night = TRUE
        GROUP BY d.week_num
        ORDER BY d.week_num;
    """).fetchdf()
    print("\n--- Weekly Night Economics (Weeks 9-16) ---")
    print(wk_night.to_string(index=False))

    # Breakeven analysis for night orders
    # What orders per store-night is needed to break even?
    be = con.execute("""
        SELECT
            city_clean AS city,
            COUNT(*) AS night_orders,
            ROUND(AVG(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order - 7.0), 2) AS cm_before_store_cost,
            ROUND(COUNT(*) / 224.0, 2) AS avg_orders_per_store_night,
            CASE
                WHEN AVG(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order - 7.0) > 0
                THEN ROUND(2300.0 / AVG(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order - 7.0), 1)
                ELSE NULL
            END AS breakeven_orders_per_store_night
        FROM delivered_orders
        WHERE since_launch = TRUE AND is_night = TRUE
        GROUP BY city_clean
        ORDER BY cm_before_store_cost DESC;
    """).fetchdf()
    print("\n--- Breakeven Orders per Store-Night (INR 2,300 fixed cost) ---")
    print(be.to_string(index=False))

    hb.to_csv(OUT / "unit_econ_hour_band.csv", index=False)
    city_dp.to_csv(OUT / "unit_econ_city_daypart.csv", index=False)
    wk_night.to_csv(OUT / "unit_econ_weekly_night.csv", index=False)
    be.to_csv(OUT / "unit_econ_breakeven.csv", index=False)


def two_sample_ttest_summary(a, b, label):
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    ma, mb = a.mean(), b.mean()
    diff = ma - mb
    t_stat, p_val = stats.ttest_ind(a, b, equal_var=False)
    se = np.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    ci_lo, ci_hi = diff - 1.96 * se, diff + 1.96 * se
    lift_pct = (diff / mb * 100.0) if mb != 0 else np.nan
    return {
        "metric": label,
        "free_delivery_mean": round(float(ma), 4),
        "control_mean": round(float(mb), 4),
        "abs_diff": round(float(diff), 4),
        "ci_95_low": round(float(ci_lo), 4),
        "ci_95_high": round(float(ci_hi), 4),
        "pct_lift": round(float(lift_pct), 2) if not np.isnan(lift_pct) else None,
        "t_stat": round(float(t_stat), 3),
        "p_value": float(p_val),
    }


def experiment_readout(con):
    print("\n================ M4 EXPERIMENT READOUT ================\n")
    exp = con.execute("SELECT * FROM experiment_assignment").fetchdf()
    cust = con.execute("SELECT customer_id, city, signup_date FROM customers").fetchdf()
    deliv = con.execute("""
        SELECT
            order_id, customer_id, city_clean, week_num, since_launch, is_night,
            gmv, discount, delivery_fee, refund_gmv, rider_cost_per_order,
            (0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order - 7.0) AS cm_var,
            (0.22 * (gmv - discount) + delivery_fee) AS net_rev,
            experiment_group
        FROM delivered_orders
    """).fetchdf()

    # 1. SRM check
    counts = exp["experiment_group"].value_counts()
    n_treat = int(counts.get("free_delivery", 0))
    n_ctrl = int(counts.get("control", 0))
    chi2_srm, p_srm = stats.chisquare([n_treat, n_ctrl], f_exp=[(n_treat + n_ctrl) / 2] * 2)
    print(f"SRM Check: free_delivery={n_treat:,}, control={n_ctrl:,}, chi2={chi2_srm:.3f}, p={p_srm:.4f}")

    # 2. Pre-launch balance check (weeks 1-8)
    pre = deliv[~deliv["since_launch"]]
    pre_user = (
        exp[["customer_id", "experiment_group"]]
        .merge(cust[["customer_id", "city"]], on="customer_id", how="left")
        .merge(
            pre.groupby("customer_id", as_index=False).agg(
                pre_orders=("order_id", "count"),
                pre_gmv=("gmv", "sum"),
                pre_discount=("discount", "sum"),
                pre_refund=("refund_gmv", "sum"),
            ),
            on="customer_id",
            how="left",
        )
        .fillna({"pre_orders": 0, "pre_gmv": 0, "pre_discount": 0, "pre_refund": 0})
    )
    t_pre = pre_user[pre_user["experiment_group"] == "free_delivery"]
    c_pre = pre_user[pre_user["experiment_group"] == "control"]
    balance = [
        two_sample_ttest_summary(t_pre["pre_orders"], c_pre["pre_orders"], "pre_orders_per_user"),
        two_sample_ttest_summary(t_pre["pre_gmv"], c_pre["pre_gmv"], "pre_gmv_per_user"),
        two_sample_ttest_summary(
            pre.loc[pre["experiment_group"] == "free_delivery", "gmv"],
            pre.loc[pre["experiment_group"] == "control", "gmv"],
            "pre_aov",
        ),
    ]
    ct_city = pd.crosstab(pre_user["experiment_group"], pre_user["city"])
    chi2_city, p_city, _, _ = stats.chi2_contingency(ct_city)
    print(f"City balance chi2={chi2_city:.3f}, p={p_city:.4f}")
    print("\n--- Pre-Launch Covariate Balance ---")
    print(pd.DataFrame(balance).to_string(index=False))

    # 3. Post-launch night metrics (user-level ITT + order-level conditional)
    post_night = deliv[deliv["since_launch"] & deliv["is_night"]]
    post_day = deliv[deliv["since_launch"] & (~deliv["is_night"])]

    user_night = (
        exp[["customer_id", "experiment_group"]]
        .merge(cust[["customer_id", "city"]], on="customer_id", how="left")
        .merge(
            post_night.groupby("customer_id", as_index=False).agg(
                night_orders=("order_id", "count"),
                night_gmv=("gmv", "sum"),
                night_net_rev=("net_rev", "sum"),
                night_cm_var=("cm_var", "sum"),
                night_refund=("refund_gmv", "sum"),
            ),
            on="customer_id",
            how="left",
        )
        .fillna(0.0)
    )
    user_night["converted_night"] = (user_night["night_orders"] >= 1).astype(float)
    user_night["repeat_night"] = (user_night["night_orders"] >= 2).astype(float)

    t_u = user_night[user_night["experiment_group"] == "free_delivery"]
    c_u = user_night[user_night["experiment_group"] == "control"]

    t_conv = t_u[t_u["converted_night"] == 1]
    c_conv = c_u[c_u["converted_night"] == 1]

    t_ord = post_night[post_night["experiment_group"] == "free_delivery"]
    c_ord = post_night[post_night["experiment_group"] == "control"]

    outcomes = [
        two_sample_ttest_summary(t_u["converted_night"], c_u["converted_night"], "night_conversion_rate"),
        two_sample_ttest_summary(t_u["night_orders"], c_u["night_orders"], "night_orders_per_user"),
        two_sample_ttest_summary(t_conv["night_orders"], c_conv["night_orders"], "night_orders_per_buyer_freq"),
        two_sample_ttest_summary(t_conv["repeat_night"], c_conv["repeat_night"], "night_repeat_rate_among_buyers"),
        two_sample_ttest_summary(t_ord["gmv"], c_ord["gmv"], "night_aov_gmv"),
        two_sample_ttest_summary(t_ord["cm_var"], c_ord["cm_var"], "night_cm_var_per_order_excl_store_cost"),
        two_sample_ttest_summary(t_u["night_cm_var"], c_u["night_cm_var"], "night_cm_var_per_user_excl_store_cost"),
        two_sample_ttest_summary(t_u["night_gmv"], c_u["night_gmv"], "night_gmv_per_user"),
    ]
    out_df = pd.DataFrame(outcomes)
    print("\n--- Post-Launch Experiment Outcomes (Free Delivery vs Control) ---")
    print(out_df.to_string(index=False))

    # 4. Novelty effect check (week-by-week weeks 9-16)
    wk_rows = []
    for wk in range(9, 17):
        wk_n = post_night[post_night["week_num"] == wk]
        wk_u = (
            exp[["customer_id", "experiment_group"]]
            .merge(
                wk_n.groupby("customer_id", as_index=False).agg(orders=("order_id", "count")),
                on="customer_id",
                how="left",
            )
            .fillna(0.0)
        )
        t_w = wk_u.loc[wk_u["experiment_group"] == "free_delivery", "orders"]
        c_w = wk_u.loc[wk_u["experiment_group"] == "control", "orders"]
        res = two_sample_ttest_summary(t_w, c_w, f"week_{wk}")
        res["week_num"] = wk
        wk_rows.append(res)
    wk_df = pd.DataFrame(wk_rows)
    slope, intercept, r_val, p_trend, std_err = stats.linregress(wk_df["week_num"], wk_df["pct_lift"])
    print("\n--- Novelty Effect: Weekly Lift in Night Orders per User ---")
    print(wk_df[["week_num", "free_delivery_mean", "control_mean", "abs_diff", "ci_95_low", "ci_95_high", "pct_lift", "p_value"]].to_string(index=False))
    print(f"Linear trend on weekly % lift: slope={slope:.3f} pp/week, R^2={r_val**2:.3f}, p={p_trend:.4f}")

    # 5. Heterogeneity by city
    city_rows = []
    for city, cgrp in user_night.groupby("city"):
        t_c = cgrp.loc[cgrp["experiment_group"] == "free_delivery", "night_orders"]
        c_c = cgrp.loc[cgrp["experiment_group"] == "control", "night_orders"]
        res = two_sample_ttest_summary(t_c, c_c, city)
        res["city"] = city
        city_rows.append(res)
    city_exp_df = pd.DataFrame(city_rows)
    print("\n--- City Heterogeneity: Night Orders per User ---")
    print(city_exp_df[["city", "free_delivery_mean", "control_mean", "abs_diff", "ci_95_low", "ci_95_high", "pct_lift", "p_value"]].to_string(index=False))

    # 6. Bonus 1: Day orders spillover (causal experiment + DiD!)
    print("\n================ BONUS 1: DO NIGHT USERS ORDER MORE DURING THE DAY? ================\n")
    # Causal (experiment): free_delivery vs control day orders per user post-launch
    post_day_u = (
        exp[["customer_id", "experiment_group"]]
        .merge(
            post_day.groupby("customer_id", as_index=False).agg(day_orders=("order_id", "count"), day_gmv=("gmv", "sum")),
            on="customer_id",
            how="left",
        )
        .fillna(0.0)
        .merge(pre_user[["customer_id", "pre_orders", "pre_gmv"]], on="customer_id", how="left")
    )
    post_day_u["did_day_orders"] = post_day_u["day_orders"] - post_day_u["pre_orders"]
    t_d = post_day_u[post_day_u["experiment_group"] == "free_delivery"]
    c_d = post_day_u[post_day_u["experiment_group"] == "control"]
    causal_day = [
        two_sample_ttest_summary(t_d["day_orders"], c_d["day_orders"], "post_day_orders_per_user"),
        two_sample_ttest_summary(t_d["did_day_orders"], c_d["did_day_orders"], "did_day_orders_post_minus_pre"),
        two_sample_ttest_summary(t_d["day_gmv"], c_d["day_gmv"], "post_day_gmv_per_user"),
    ]
    print("--- Causal Check (Free Delivery vs Control Day Orders) ---")
    print(pd.DataFrame(causal_day).to_string(index=False))

    # Observational DiD: Night buyers vs non-night buyers (pre vs post day orders)
    obs = post_day_u.merge(user_night[["customer_id", "converted_night"]], on="customer_id", how="left")
    obs_sum = obs.groupby("converted_night").agg(
        users=("customer_id", "count"),
        pre_day_orders=("pre_orders", "mean"),
        post_day_orders=("day_orders", "mean"),
        delta_day_orders=("did_day_orders", "mean"),
    ).reset_index()
    print("\n--- Observational DiD: Night Buyers (1) vs Non-Night Buyers (0) ---")
    print(obs_sum.to_string(index=False))

    exp_summary = {
        "srm": {"free_delivery_users": n_treat, "control_users": n_ctrl, "chi2": round(float(chi2_srm), 4), "p_value": round(float(p_srm), 4)},
        "city_balance": {"chi2": round(float(chi2_city), 4), "p_value": round(float(p_city), 4)},
        "pre_balance": balance,
        "outcomes": outcomes,
        "novelty_trend": {"slope_pp_per_week": round(float(slope), 4), "r_squared": round(float(r_val**2), 4), "p_value": round(float(p_trend), 4)},
        "causal_day_spillover": causal_day,
        "obs_did_day_orders": obs_sum.to_dict(orient="records"),
    }
    with open(OUT / "experiment_summary.json", "w") as f:
        json.dump(exp_summary, f, indent=2)
    out_df.to_csv(OUT / "experiment_outcomes.csv", index=False)
    wk_df.to_csv(OUT / "experiment_weekly_lift.csv", index=False)
    city_exp_df.to_csv(OUT / "experiment_city_lift.csv", index=False)


def forecast_4w(con):
    print("\n================ BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (WEEKS 17-20) ================\n")
    wk = con.execute("""
        SELECT week_num, COUNT(*) AS night_orders
        FROM delivered_orders
        WHERE since_launch = TRUE AND is_night = TRUE
        GROUP BY week_num
        ORDER BY week_num;
    """).fetchdf()
    x = wk["week_num"].values.astype(float)
    y = wk["night_orders"].values.astype(float)
    n = len(x)
    slope, intercept, r_val, p_val, std_err = stats.linregress(x, y)
    y_hat = intercept + slope * x
    resid = y - y_hat
    s_err = np.sqrt(np.sum(resid**2) / (n - 2))
    x_bar = x.mean()
    sxx = np.sum((x - x_bar) ** 2)
    t_crit = stats.t.ppf(0.975, df=n - 2)

    fc_rows = []
    for w_f in [17, 18, 19, 20]:
        pred = intercept + slope * w_f
        se_pred = s_err * np.sqrt(1 + 1 / n + ((w_f - x_bar) ** 2) / sxx)
        fc_rows.append({
            "week_num": w_f,
            "forecast_orders": round(float(pred), 1),
            "pi_95_low": round(float(pred - t_crit * se_pred), 1),
            "pi_95_high": round(float(pred + t_crit * se_pred), 1),
        })
    fc_df = pd.DataFrame(fc_rows)
    print(f"Linear trend fit (Weeks 9-16): slope={slope:.2f} orders/week, intercept={intercept:.1f}, R^2={r_val**2:.3f}, p={p_val:.4f}")
    print(fc_df.to_string(index=False))

    # City-level shares (stable over W9-W16)
    city_share = con.execute("""
        SELECT city_clean AS city, COUNT(*) * 1.0 / SUM(COUNT(*)) OVER () AS share
        FROM delivered_orders
        WHERE since_launch = TRUE AND is_night = TRUE
        GROUP BY city_clean
        ORDER BY share DESC;
    """).fetchdf()
    print("\n--- City Night Share (for Forecast Disaggregation) ---")
    print(city_share.to_string(index=False))

    wk.to_csv(OUT / "night_weekly_actuals.csv", index=False)
    fc_df.to_csv(OUT / "night_4w_forecast.csv", index=False)
    with open(OUT / "forecast_meta.json", "w") as f:
        json.dump({"slope": round(float(slope), 3), "intercept": round(float(intercept), 2), "r2": round(float(r_val**2), 4), "p_value": round(float(p_val), 4)}, f, indent=2)


def main():
    con = duckdb.connect(str(DB_PATH), read_only=True)
    run_12_questions(con)
    unit_economics(con)
    experiment_readout(con)
    forecast_4w(con)
    con.close()
    print("\nAll analyses complete!")


if __name__ == "__main__":
    main()
