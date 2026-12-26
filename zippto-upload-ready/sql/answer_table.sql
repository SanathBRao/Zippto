-- Zippto Night Owl: 12 Business Questions (DuckDB SQL)

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_all_16w
FROM delivered_orders;

-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT
    RANK() OVER (ORDER BY SUM(gmv - refund_gmv) DESC) AS city_rank,
    city_clean AS city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS total_refunds,
    ROUND(SUM(gmv - refund_gmv), 2) AS net_gmv
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY city_clean
ORDER BY net_gmv DESC;

-- Q3: What share of orders since launch are night orders (%)?
SELECT
    COUNT(*) AS total_orders_since_launch,
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM delivered_orders
WHERE since_launch = TRUE;

-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(MEDIAN(gmv), 2) AS median_gmv
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q5: What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?
SELECT
    day_part,
    COUNT(*) AS orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q6: What is the contribution margin per order for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?
WITH store_night_cost AS (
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
ORDER BY o.day_part DESC;

-- Q7: Which city has the most negative contribution margin per night order?
WITH city_store_nights AS (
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
ORDER BY cm_per_night_order ASC;

-- Q8: What is the night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM delivered_orders
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
SELECT
    day_part,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_pct,
    ROUND(100.0 * AVG(CASE WHEN has_refund THEN 1.0 ELSE 0.0 END), 2) AS order_refund_incidence_pct
FROM delivered_orders
WHERE since_launch = TRUE
GROUP BY day_part
ORDER BY day_part DESC;

-- Q10: How many duplicate order rows did you remove?
WITH raw_ranked AS (
    SELECT
        order_id,
        status,
        ROW_NUMBER() OVER (PARTITION BY order_id, status ORDER BY source_system) AS rn
    FROM raw_orders
)
SELECT
    COUNT(*) AS raw_rows,
    SUM(CASE WHEN rn > 1 THEN 1 ELSE 0 END) AS duplicate_rows_removed
FROM raw_ranked;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS utc_raw_rows,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_rows,
    SUM(CASE WHEN CAST(created_at AS VARCHAR) LIKE '%Z' THEN 1 ELSE 0 END) AS ends_with_z_rows
FROM raw_orders
WHERE source_system = 'legacy_pos';

-- Q12: Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?
WITH user_night AS (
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
ORDER BY experiment_group DESC;
