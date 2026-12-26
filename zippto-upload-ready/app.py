"""Zippto Night Owl — Executive Analytics Dashboard (Streamlit + DuckDB + Plotly)."""
import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "data" / "clean" / "zippto.duckdb"
CLEAN_DIR = BASE / "data" / "clean"
OUT = BASE / "outputs"


def get_duckdb_conn():
    """Return a DuckDB connection backed by zippto.duckdb if present, else in-memory parquet views."""
    if DB_PATH.exists():
        return duckdb.connect(str(DB_PATH), read_only=True)
    con = duckdb.connect(":memory:")
    d_path = str(CLEAN_DIR / "delivered_orders.parquet").replace("\\", "/")
    s_path = str(CLEAN_DIR / "store_nights.parquet").replace("\\", "/")
    con.execute(f"CREATE VIEW delivered_orders AS SELECT * FROM read_parquet('{d_path}')")
    con.execute(f"CREATE VIEW store_nights AS SELECT * FROM read_parquet('{s_path}')")
    return con

st.set_page_config(
    page_title="Zippto Night Owl | Unit Economics & Experiment Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .metric-card {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 10px;
        padding: 14px 16px;
    }
    .stTabs [data-baseweb="tab-list"] { gap: 8px; }
    .stTabs [data-baseweb="tab"] {
        font-weight: 600;
        padding: 8px 16px;
    }
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=3600)
def load_data():
    con = get_duckdb_conn()
    orders = con.execute("""
        SELECT
            order_id, customer_id, store_id, city_clean AS city,
            order_date_ist, hour_ist, hour_band, day_part, is_night,
            since_launch, week_num, gmv, discount, delivery_fee,
            refund_gmv, has_refund, promo_code, promised_minutes,
            delivered_minutes, is_on_time, rider_cost_per_order,
            experiment_group, night_enabled
        FROM delivered_orders
    """).fetchdf()
    store_nights = con.execute("""
        SELECT
            store_id, city, order_date_ist,
            (DATE_DIFF('day', DATE '2026-08-03', CAST(order_date_ist AS DATE)) // 7) + 1 AS week_num,
            night_order_count
        FROM store_nights
    """).fetchdf()
    con.close()
    return orders, store_nights


@st.cache_data(ttl=3600)
def load_artifacts():
    with open(OUT / "answers_12q.json") as f:
        answers_12q = json.load(f)
    with open(OUT / "experiment_summary.json") as f:
        exp_summary = json.load(f)
    with open(OUT / "audit_summary.json") as f:
        audit_summary = json.load(f)
    with open(OUT / "forecast_meta.json") as f:
        forecast_meta = json.load(f)
    exp_weekly = pd.read_csv(OUT / "experiment_weekly_lift.csv")
    exp_city = pd.read_csv(OUT / "experiment_city_lift.csv")
    exp_outcomes = pd.read_csv(OUT / "experiment_outcomes.csv")
    fc_actuals = pd.read_csv(OUT / "night_weekly_actuals.csv")
    fc_pred = pd.read_csv(OUT / "night_4w_forecast.csv")
    breakeven = pd.read_csv(OUT / "unit_econ_breakeven.csv")
    return (
        answers_12q, exp_summary, audit_summary, forecast_meta,
        exp_weekly, exp_city, exp_outcomes, fc_actuals, fc_pred, breakeven
    )


def compute_metrics(df_f: pd.DataFrame, sn_f: pd.DataFrame):
    n = len(df_f)
    if n == 0:
        return dict(orders=0, gross_gmv=0, net_gmv=0, aov=0, net_rev_po=0, rider_po=0,
                    pack_po=0, store_po=0, cm_po=0, total_cm=0, repeat_rate=0,
                    on_time=0, refund_rate=0, total_store_cost=0)
    gross_gmv = df_f["gmv"].sum()
    refunds = df_f["refund_gmv"].sum()
    net_gmv = gross_gmv - refunds
    aov = gross_gmv / n
    net_rev = (0.22 * (df_f["gmv"] - df_f["discount"]) + df_f["delivery_fee"]).sum()
    rider_cost = df_f["rider_cost_per_order"].sum()
    pack_cost = 7.0 * n
    # Night store cost applies only if Night orders are in scope
    n_night_orders = int(df_f["is_night"].sum())
    total_store_cost = len(sn_f) * 2300.0 if n_night_orders > 0 else 0.0
    total_cm = net_rev - rider_cost - pack_cost - total_store_cost
    cust_counts = df_f.groupby("customer_id")["order_id"].count()
    repeat_rate = 100.0 * (cust_counts >= 2).mean() if len(cust_counts) else 0.0
    on_time = 100.0 * df_f["is_on_time"].mean()
    refund_rate = 100.0 * refunds / gross_gmv if gross_gmv else 0.0
    return dict(
        orders=n,
        gross_gmv=gross_gmv,
        net_gmv=net_gmv,
        aov=aov,
        net_rev_po=net_rev / n,
        rider_po=rider_cost / n,
        pack_po=7.0,
        store_po=total_store_cost / n,
        cm_po=total_cm / n,
        total_cm=total_cm,
        repeat_rate=repeat_rate,
        on_time=on_time,
        refund_rate=refund_rate,
        total_store_cost=total_store_cost,
    )


def run_ask_data(question: str):
    """Intent-routed local DuckDB query engine (no API key required)."""
    q = question.lower().strip()
    if any(k in q for k in ["refund", "return"]):
        sql = """SELECT day_part, city_clean AS city, COUNT(*) AS orders,
       ROUND(SUM(gmv), 2) AS gross_gmv, ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
       ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct
FROM delivered_orders WHERE since_launch = TRUE
GROUP BY 1, 2 ORDER BY refund_rate_pct DESC;"""
        note = "Refund rate (refunded GMV / gross GMV) by day part and city since launch."
    elif any(k in q for k in ["on-time", "ontime", "late", "delivery time", "sla", "minutes"]):
        sql = """SELECT city_clean AS city, day_part,
       COUNT(*) AS orders,
       ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
       ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
       ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM delivered_orders WHERE since_launch = TRUE
GROUP BY 1, 2 ORDER BY day_part DESC, on_time_pct DESC;"""
        note = "On-time delivery % and average delivery time by city and day part since launch."
    elif any(k in q for k in ["repeat", "habit", "loyal", "retention"]):
        sql = """WITH c AS (
    SELECT city_clean AS city, customer_id, COUNT(*) AS n_orders
    FROM delivered_orders WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY 1, 2
)
SELECT city, COUNT(*) AS night_customers,
       SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
       ROUND(100.0 * AVG(CASE WHEN n_orders >= 2 THEN 1.0 ELSE 0.0 END), 2) AS repeat_rate_pct,
       ROUND(AVG(n_orders), 2) AS avg_night_orders_per_buyer
FROM c GROUP BY 1 ORDER BY repeat_rate_pct DESC;"""
        note = "Night repeat rate (2+ orders among night buyers) by city since launch."
    elif any(k in q for k in ["experiment", "free delivery", "control", "lift", "a/b", "ab test", "novelty"]):
        sql = """SELECT d.week_num, d.experiment_group,
       COUNT(*) AS night_orders,
       ROUND(AVG(d.gmv), 2) AS aov,
       ROUND(AVG(d.delivery_fee), 2) AS avg_fee,
       ROUND(AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0), 2) AS var_cm_per_order
FROM delivered_orders d
WHERE d.since_launch = TRUE AND d.is_night = TRUE
GROUP BY 1, 2 ORDER BY 1, 2;"""
        note = "Weekly night orders, AOV, fee, and variable CM/order by experiment group."
    elif any(k in q for k in ["store", "worst", "best", "bottom", "top"]):
        sql = """WITH sn AS (
    SELECT store_id, city AS city_clean, COUNT(*) AS nights, COUNT(*) * 2300.0 AS store_cost
    FROM store_nights GROUP BY 1, 2
)
SELECT d.store_id, d.city_clean AS city, COUNT(*) AS night_orders,
       ROUND(COUNT(*) * 1.0 / MAX(sn.nights), 2) AS orders_per_night,
       ROUND(AVG(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0) - MAX(sn.store_cost)/COUNT(*), 2) AS cm_per_night_order,
       ROUND(SUM(0.22 * (d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0) - MAX(sn.store_cost), 2) AS total_night_cm
FROM delivered_orders d JOIN sn USING (store_id)
WHERE d.since_launch = TRUE AND d.is_night = TRUE
GROUP BY 1, 2 ORDER BY cm_per_night_order ASC;"""
        note = "Store-level night profitability across all 16 night-enabled stores."
    elif any(k in q for k in ["hour", "midnight", "1am", "2am", "3am", "band"]):
        sql = """SELECT hour_ist, COUNT(*) AS orders,
       ROUND(AVG(gmv), 2) AS aov_gmv,
       ROUND(AVG(rider_cost_per_order), 2) AS rider_cost,
       ROUND(AVG(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order - 7.0), 2) AS var_cm_per_order
FROM delivered_orders WHERE since_launch = TRUE
GROUP BY 1 ORDER BY 1;"""
        note = "Orders, AOV, rider cost, and variable CM/order by hour of day (IST)."
    elif any(k in q for k in ["promo", "discount", "night15", "save15", "coupon"]):
        sql = """SELECT day_part, COALESCE(promo_code, 'NONE') AS promo_code,
       COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov,
       ROUND(AVG(discount), 2) AS avg_discount,
       ROUND(AVG(0.22 * (gmv - discount) + delivery_fee - rider_cost_per_order - 7.0), 2) AS var_cm_per_order
FROM delivered_orders WHERE since_launch = TRUE
GROUP BY 1, 2 ORDER BY 1 DESC, orders DESC;"""
        note = "Promo code usage and variable CM/order since launch."
    else:
        sql = """WITH csn AS (
    SELECT city AS city_clean, COUNT(*) * 2300.0 AS store_cost FROM store_nights GROUP BY 1
)
SELECT d.city_clean AS city, COUNT(*) AS night_orders,
       ROUND(AVG(d.gmv), 2) AS aov,
       ROUND(SUM(d.gmv - d.refund_gmv), 2) AS net_gmv,
       ROUND(AVG(0.22*(d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0) - MAX(csn.store_cost)/COUNT(*), 2) AS cm_per_order,
       ROUND(SUM(0.22*(d.gmv - d.discount) + d.delivery_fee - d.rider_cost_per_order - 7.0) - MAX(csn.store_cost), 2) AS total_cm
FROM delivered_orders d JOIN csn USING (city_clean)
WHERE d.since_launch = TRUE AND d.is_night = TRUE
GROUP BY 1 ORDER BY cm_per_order ASC;"""
        note = "Default city summary of Night Owl unit economics since launch."

    con = get_duckdb_conn()
    res_df = con.execute(sql).fetchdf()
    con.close()
    return note, sql, res_df


def main():
    orders, store_nights = load_data()
    (
        answers_12q, exp_summary, audit_summary, forecast_meta,
        exp_weekly, exp_city, exp_outcomes, fc_actuals, fc_pred, breakeven
    ) = load_artifacts()

    st.title("🦉 Zippto Night Owl: Late-Night Profitability Analysis")
    st.caption(
        "16 weeks (3 Aug – 22 Nov 2026) · Night launch: Week 9 (28 Sep 2026, 00:00 IST) · "
        f"{audit_summary['delivered_orders_clean']:,} cleaned delivered orders · "
        "Decision: **Stop free night delivery & consolidate Gurugram/Hyderabad stores**"
    )

    # Sidebar filters
    st.sidebar.header("Filters")
    since_launch_only = st.sidebar.checkbox("Since Launch only (Weeks 9–16)", value=True)
    all_cities = sorted(orders["city"].unique())
    sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)
    all_bands = ["00-04 (Night)", "06-22 (Day)", "22-24 (Late Eve)"]
    sel_bands = st.sidebar.multiselect("Hour Band (IST)", all_bands, default=all_bands)
    min_w, max_w = (9, 16) if since_launch_only else (1, 16)
    wk_range = st.sidebar.slider("Week Range", min_value=1, max_value=16, value=(min_w, max_w))
    all_grps = ["free_delivery", "control"]
    sel_grps = st.sidebar.multiselect("Experiment Group", all_grps, default=all_grps)

    mask = (
        orders["city"].isin(sel_cities)
        & orders["hour_band"].isin(sel_bands)
        & orders["week_num"].between(wk_range[0], wk_range[1])
        & orders["experiment_group"].isin(sel_grps)
    )
    if since_launch_only:
        mask &= orders["since_launch"]
    df_f = orders[mask]

    sn_mask = (
        store_nights["city"].isin(sel_cities)
        & store_nights["week_num"].between(wk_range[0], wk_range[1])
    )
    sn_f = store_nights[sn_mask]

    m = compute_metrics(df_f, sn_f)

    # Top KPI strip
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Delivered Orders", f"{m['orders']:,}")
    c2.metric("Net GMV", f"₹{m['net_gmv']/1e6:.2f}M", f"Gross ₹{m['gross_gmv']/1e6:.2f}M")
    c3.metric("AOV (GMV)", f"₹{m['aov']:.2f}")
    c4.metric("CM / Order", f"₹{m['cm_po']:.2f}", f"Total ₹{m['total_cm']/1e5:.2f}L")
    c5.metric("Repeat Rate", f"{m['repeat_rate']:.1f}%")
    c6.metric("On-Time %", f"{m['on_time']:.2f}%", f"Refund {m['refund_rate']:.2f}%", delta_color="off")

    tabs = st.tabs([
        "📊 Executive Overview",
        "💰 Unit Economics & Drill-down",
        "🧪 Experiment Readout (A/B)",
        "📋 12 Business Questions",
        "🔮 Forecast & Spillover (Bonus)",
        "💬 Ask the Data (Bonus)",
    ])

    # TAB 1: Overview
    with tabs[0]:
        col_l, col_r = st.columns(2)
        with col_l:
            st.subheader("Weekly Orders: Night vs Day")
            wk_df = df_f.groupby(["week_num", "day_part"]).size().reset_index(name="orders")
            fig_wk = px.bar(
                wk_df, x="week_num", y="orders", color="day_part",
                color_discrete_map={"Night": "#1e293b", "Day": "#0ea5e9"},
                labels={"week_num": "Week", "orders": "Delivered Orders", "day_part": "Day Part"},
                barmode="stack",
            )
            fig_wk.update_layout(height=360, margin=dict(t=20, b=20))
            st.plotly_chart(fig_wk, use_container_width=True)

        with col_r:
            st.subheader("Contribution Margin per Order by City & Day Part")
            rows = []
            for city in sel_cities:
                for dp in ["Night", "Day"]:
                    sub = df_f[(df_f["city"] == city) & (df_f["day_part"] == dp)]
                    if len(sub) == 0:
                        continue
                    sn_sub = sn_f[sn_f["city"] == city] if dp == "Night" else sn_f.iloc[0:0]
                    cm = compute_metrics(sub, sn_sub)
                    rows.append({"City": city, "Day Part": dp, "CM / Order (₹)": round(cm["cm_po"], 2), "Orders": cm["orders"]})
            if rows:
                cm_city_df = pd.DataFrame(rows)
                fig_cm = px.bar(
                    cm_city_df, x="City", y="CM / Order (₹)", color="Day Part", barmode="group",
                    color_discrete_map={"Night": "#ef4444", "Day": "#10b981"},
                    text="CM / Order (₹)",
                )
                fig_cm.add_hline(y=0, line_dash="dash", line_color="#475569")
                fig_cm.update_traces(texttemplate="₹%{text:.1f}", textposition="outside")
                fig_cm.update_layout(height=360, margin=dict(t=20, b=20))
                st.plotly_chart(fig_cm, use_container_width=True)

        st.info(
            "**Bottom Line:** Night orders lose **₹21.52/order** overall (−₹6.32L over 8 weeks), "
            "while Day orders earn **+₹97.17/order** (+₹1.40Cr). The night loss is driven by "
            "**fixed night store cost dilution** in Hyderabad (−₹52.14/order) and Gurugram (−₹50.65/order) "
            "plus the **₹25 free-delivery subsidy**, whose lift decayed from **+36.6% (W9) to 0.0% (W16)**."
        )

    # TAB 2: Unit Economics & Drill-down
    with tabs[1]:
        col_a, col_b = st.columns(2)
        with col_a:
            st.subheader("Unit Economics Waterfall (Night vs Day, Since Launch)")
            dp_choice = st.radio("Select segment", ["Night", "Day"], horizontal=True)
            sub_w = orders[orders["since_launch"] & (orders["day_part"] == dp_choice)]
            sn_w = store_nights if dp_choice == "Night" else store_nights.iloc[0:0]
            mw = compute_metrics(sub_w, sn_w)
            gm_goods = (0.22 * (sub_w["gmv"] - sub_w["discount"])).mean()
            del_fee = sub_w["delivery_fee"].mean()
            fig_wf = go.Figure(go.Waterfall(
                orientation="v",
                measure=["relative", "relative", "relative", "relative", "relative", "total"],
                x=["22% GM on<br>Net GMV", "Delivery<br>Fee", "Rider<br>Cost", "Packaging<br>Cost", "Night Store<br>Cost", "Contribution<br>Margin"],
                y=[gm_goods, del_fee, -mw["rider_po"], -mw["pack_po"], -mw["store_po"], mw["cm_po"]],
                text=[f"+₹{gm_goods:.1f}", f"+₹{del_fee:.1f}", f"-₹{mw['rider_po']:.1f}", f"-₹{mw['pack_po']:.1f}", f"-₹{mw['store_po']:.1f}", f"₹{mw['cm_po']:.2f}"],
                textposition="outside",
                increasing=dict(marker=dict(color="#10b981")),
                decreasing=dict(marker=dict(color="#ef4444")),
                totals=dict(marker=dict(color="#0ea5e9" if mw["cm_po"] >= 0 else "#dc2626")),
            ))
            fig_wf.update_layout(height=380, margin=dict(t=30, b=20), yaxis_title="₹ per Order")
            st.plotly_chart(fig_wf, use_container_width=True)

        with col_b:
            st.subheader("Breakeven Analysis: Actual vs Needed Orders / Store-Night")
            be_plot = breakeven.copy()
            be_plot["breakeven_at_₹25_fee"] = 37.1
            fig_be = go.Figure()
            fig_be.add_bar(x=be_plot["city"], y=be_plot["avg_orders_per_store_night"], name="Actual Orders / Store-Night", marker_color="#0ea5e9")
            fig_be.add_scatter(x=be_plot["city"], y=be_plot["breakeven_orders_per_store_night"], name="Breakeven (Current Mix)", mode="markers+lines", marker=dict(size=10, color="#ef4444"))
            fig_be.add_scatter(x=be_plot["city"], y=be_plot["breakeven_at_₹25_fee"], name="Breakeven (₹25 Fee Restored)", mode="markers+lines", marker=dict(size=10, color="#10b981"), line=dict(dash="dash"))
            fig_be.update_layout(height=380, margin=dict(t=30, b=20), yaxis_title="Orders / Store-Night")
            st.plotly_chart(fig_be, use_container_width=True)

        st.subheader("Store-Level Night Drill-Down (All 16 Night-Enabled Stores)")
        night_f = df_f[df_f["is_night"]]
        if len(night_f) > 0:
            sn_agg = sn_f.groupby(["store_id", "city"], as_index=False).agg(nights=("order_date_ist", "count"))
            sn_agg["store_cost"] = sn_agg["nights"] * 2300.0
            st_agg = night_f.groupby(["store_id", "city"], as_index=False).agg(
                night_orders=("order_id", "count"),
                gross_gmv=("gmv", "sum"),
                avg_fee=("delivery_fee", "mean"),
                var_cm=("gmv", lambda s: 0.0),
                on_time_pct=("is_on_time", lambda s: 100.0 * s.mean()),
            )
            var_cm_s = night_f.assign(v=0.22 * (night_f["gmv"] - night_f["discount"]) + night_f["delivery_fee"] - night_f["rider_cost_per_order"] - 7.0)
            st_v = var_cm_s.groupby("store_id")["v"].sum().rename("total_var_cm")
            st_tbl = sn_agg.merge(st_agg, on=["store_id", "city"], how="left").merge(st_v, on="store_id", how="left").fillna(0)
            st_tbl["orders_per_night"] = (st_tbl["night_orders"] / st_tbl["nights"]).round(2)
            st_tbl["total_cm"] = (st_tbl["total_var_cm"] - st_tbl["store_cost"]).round(2)
            st_tbl["cm_per_order"] = np.where(st_tbl["night_orders"] > 0, (st_tbl["total_cm"] / st_tbl["night_orders"]).round(2), np.nan)
            st.dataframe(
                st_tbl[["store_id", "city", "night_orders", "orders_per_night", "avg_fee", "on_time_pct", "cm_per_order", "total_cm"]]
                .sort_values("cm_per_order"),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.warning("No night orders in current filter selection.")

    # TAB 3: Experiment Readout
    with tabs[2]:
        srm = exp_summary["srm"]
        st.success(
            f"**Randomization Valid:** SRM check `free_delivery`={srm['free_delivery_users']:,} vs "
            f"`control`={srm['control_users']:,} (χ²={srm['chi2']}, p={srm['p_value']}) · "
            f"City balance p={exp_summary['city_balance']['p_value']} · Pre-launch orders/user diff p=0.826."
        )
        col_e1, col_e2 = st.columns(2)
        with col_e1:
            st.subheader("Novelty Effect: Weekly % Lift in Night Orders / User")
            fig_nov = go.Figure()
            fig_nov.add_bar(
                x=exp_weekly["week_num"], y=exp_weekly["pct_lift"],
                marker_color=np.where(exp_weekly["p_value"] < 0.05, "#0ea5e9", "#94a3b8"),
                text=exp_weekly["pct_lift"].round(1), textposition="outside",
                name="Weekly % Lift",
            )
            nt = exp_summary["novelty_trend"]
            st.caption(f"Linear decay: **{nt['slope_pp_per_week']:.2f} pp/week**, R²={nt['r_squared']:.3f}, p={nt['p_value']:.4f} (grey = not sig at 5%)")
            fig_nov.add_hline(y=0, line_color="#334155")
            fig_nov.update_traces(texttemplate="%{text:+.1f}%", selector=dict(type="bar"))
            fig_nov.update_layout(height=360, xaxis_title="Week", yaxis_title="% Lift vs Control", margin=dict(t=20, b=20))
            st.plotly_chart(fig_nov, use_container_width=True)

        with col_e2:
            st.subheader("Treatment Lift by City (95% CI)")
            fig_city_e = go.Figure()
            fig_city_e.add_scatter(
                x=exp_city["city"], y=exp_city["abs_diff"],
                error_y=dict(
                    type="data",
                    array=exp_city["ci_95_high"] - exp_city["abs_diff"],
                    arrayminus=exp_city["abs_diff"] - exp_city["ci_95_low"],
                ),
                mode="markers", marker=dict(size=12, color="#6366f1"),
                name="Night Orders / User Lift",
            )
            fig_city_e.add_hline(y=0, line_dash="dash", line_color="#ef4444")
            fig_city_e.update_layout(height=360, yaxis_title="Lift (Night Orders / User)", margin=dict(t=20, b=20))
            st.plotly_chart(fig_city_e, use_container_width=True)

        st.subheader("Experiment Outcomes Summary Table (ITT & Order-Level)")
        st.dataframe(exp_outcomes, use_container_width=True, hide_index=True)

    # TAB 4: 12 Business Questions
    with tabs[3]:
        st.subheader("The 12 Business Questions — Answers & DuckDB SQL")
        for qid, item in answers_12q.items():
            with st.expander(f"**{qid}:** {item['question']}", expanded=(qid in ["Q1", "Q6", "Q7", "Q12"])):
                st.dataframe(pd.DataFrame(item["rows"]), use_container_width=True, hide_index=True)
                st.code(item["sql"], language="sql")

    # TAB 5: Bonus Forecast & Spillover
    with tabs[4]:
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            st.subheader("4-Week Night Demand Forecast (Weeks 17–20)")
            fig_fc = go.Figure()
            fig_fc.add_scatter(x=fc_actuals["week_num"], y=fc_actuals["night_orders"], mode="lines+markers", name="Actual (W9–W16)", line=dict(color="#0ea5e9", width=3))
            fig_fc.add_scatter(x=fc_pred["week_num"], y=fc_pred["forecast_orders"], mode="lines+markers", name="Forecast (W17–W20)", line=dict(color="#f97316", dash="dash", width=3))
            fig_fc.add_scatter(
                x=pd.concat([fc_pred["week_num"], fc_pred["week_num"][::-1]]),
                y=pd.concat([fc_pred["pi_95_high"], fc_pred["pi_95_low"][::-1]]),
                fill="toself", fillcolor="rgba(249,115,22,0.18)", line=dict(color="rgba(0,0,0,0)"),
                name="95% Prediction Interval",
            )
            fig_fc.update_layout(height=360, xaxis_title="Week", yaxis_title="Night Orders", margin=dict(t=20, b=20))
            st.plotly_chart(fig_fc, use_container_width=True)
            st.caption(f"Trend: {forecast_meta['slope']:.1f} orders/week (R²={forecast_meta['r2']:.3f}, p={forecast_meta['p_value']:.4f})")

        with col_f2:
            st.subheader("Day-Order Spillover Check (Do Nights Build a Habit?)")
            st.markdown("""
            **Causal Experiment Test (Free Delivery vs Control):**
            - Post-launch day orders/user: **3.4539 vs 3.4213** (`+0.0326`, +0.95%, *p = 0.275* — **not significant**)
            - Difference-in-Differences (Post − Pre): `+0.0392` orders/user (*p = 0.125* — **not significant**)
            - Post-launch day GMV/user: **₹1,991 vs ₹1,964** (+1.39%, *p = 0.126* — **not significant**)

            **Observational DiD (Night Buyers vs Non-Night Buyers):**
            - Night buyers' day orders Δ: **−0.015** orders/user (3.454 → 3.439)
            - Non-night buyers' day orders Δ: **+0.038** orders/user (3.399 → 3.437)

            **Conclusion:** No evidence that night delivery builds a daytime ordering habit.
            """)
            st.dataframe(fc_pred, use_container_width=True, hide_index=True)

    # TAB 6: Ask the Data
    with tabs[5]:
        st.subheader("💬 Ask the Data (Live DuckDB SQL)")
        st.caption("Ask a question about Zippto Night Owl — runs live SQL against `zippto.duckdb` with zero external API keys.")
        examples = [
            "Which store is losing the most money at night?",
            "Show refund rate by city and day part",
            "How does on-time % compare across cities?",
            "Show night repeat rate by city",
            "Compare free delivery vs control by week",
            "Show promo code usage and variable margin",
            "Show hourly orders and variable margin",
        ]
        sel_ex = st.selectbox("Quick questions", ["(Type your own below)"] + examples)
        user_q = st.text_input("Your question", value="" if sel_ex.startswith("(") else sel_ex, placeholder="e.g., Which store loses the most at night?")
        if st.button("Run Query", type="primary") and user_q.strip():
            note, sql, res_df = run_ask_data(user_q)
            st.success(note)
            st.dataframe(res_df, use_container_width=True, hide_index=True)
            with st.expander("View DuckDB SQL"):
                st.code(sql, language="sql")


if __name__ == "__main__":
    main()
