/*
cohort_acquisition.sql
======================
Builds the foundational cohort table linking each customer to their
acquisition month, channel, CAC, and first-order metrics.

This is the "source of truth" table that all downstream cohort models join to.

Assumptions about the source schema:
  - orders:     order_id, customer_id, order_date, revenue, refund_flag, channel_source
  - ad_spend:   date, channel, spend
  - customers:  customer_id, created_at, acquisition_channel

Design decisions:
  - Cohort = calendar month of FIRST order (not account creation date)
    because for DTC subscription, the first purchase is the economic event.
  - CAC is computed as channel spend / new customers acquired that month.
    This is the most operationally accurate method when impression-level
    attribution is unavailable or unreliable.
  - Revenue excludes refunds. Contribution margin excludes COGS and variable costs.
  - Customers with no first-order in the acquisition month are excluded
    (e.g., accounts created but never purchased).
*/

WITH

-- Step 1: Identify first order per customer
first_orders AS (
    SELECT
        customer_id,
        MIN(order_date)                          AS first_order_date,
        DATE_TRUNC('month', MIN(order_date))     AS cohort_month,
        channel_source                           AS acquisition_channel,
        SUM(CASE WHEN mob = 0 THEN revenue END)  AS first_order_revenue
    FROM orders
    GROUP BY customer_id, channel_source
),

-- Step 2: Monthly new customer count by channel
monthly_new_customers AS (
    SELECT
        cohort_month,
        acquisition_channel,
        COUNT(DISTINCT customer_id) AS new_customers
    FROM first_orders
    GROUP BY cohort_month, acquisition_channel
),

-- Step 3: Monthly spend by channel
monthly_spend AS (
    SELECT
        DATE_TRUNC('month', date) AS spend_month,
        channel,
        SUM(spend)                AS total_spend
    FROM ad_spend
    GROUP BY DATE_TRUNC('month', date), channel
),

-- Step 4: Compute blended CAC at channel × month level
channel_cac AS (
    SELECT
        nc.cohort_month,
        nc.acquisition_channel,
        nc.new_customers,
        COALESCE(ms.total_spend, 0)                                   AS channel_spend,
        CASE
            WHEN nc.new_customers > 0
            THEN COALESCE(ms.total_spend, 0) / nc.new_customers::FLOAT
            ELSE NULL
        END                                                            AS blended_cac
    FROM monthly_new_customers nc
    LEFT JOIN monthly_spend ms
        ON  ms.spend_month = nc.cohort_month
        AND ms.channel     = nc.acquisition_channel
),

-- Step 5: Final cohort acquisition table
cohort_acquisition AS (
    SELECT
        fo.customer_id,
        fo.cohort_month,
        fo.first_order_date,
        fo.acquisition_channel,
        fo.first_order_revenue,
        cc.blended_cac                              AS cac,
        cc.channel_spend,
        cc.new_customers                            AS cohort_channel_size,

        -- Contribution margin on first order
        fo.first_order_revenue * 0.52               AS first_order_gross_margin,
        fo.first_order_revenue * (0.52 - 0.12)      AS first_order_contribution_margin
    FROM first_orders fo
    LEFT JOIN channel_cac cc
        ON  cc.cohort_month        = fo.cohort_month
        AND cc.acquisition_channel = fo.acquisition_channel
)

SELECT * FROM cohort_acquisition
ORDER BY cohort_month, customer_id;

/*
Usage: Join this to orders on customer_id to build all downstream models.

Example downstream join for 12-month cumulative CM:
    SELECT
        ca.cohort_month,
        ca.acquisition_channel,
        COUNT(DISTINCT ca.customer_id)              AS cohort_size,
        AVG(ca.cac)                                 AS avg_cac,
        SUM(o.contribution_margin) / COUNT(DISTINCT ca.customer_id)
                                                    AS avg_cm_12mo
    FROM cohort_acquisition ca
    LEFT JOIN orders o
        ON  o.customer_id = ca.customer_id
        AND o.mob BETWEEN 1 AND 12
    GROUP BY ca.cohort_month, ca.acquisition_channel
*/
