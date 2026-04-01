/*
channel_cm_summary.sql
======================
Builds the core channel economics table used for monthly acquisition decisions.
Links spend, CAC, cohort retention, and 12/24-month contribution margin
into a single decision-ready view.

This is the table leadership looks at to answer:
  "Where should we scale, hold, or cut this month?"

Refresh cadence: monthly (run after close of prior month's orders)
Owner: Growth Analytics
Consumers: Growth, Finance, Executive team
*/

WITH

-- Monthly spend and customer acquisition by channel
channel_spend_acq AS (
    SELECT
        DATE_TRUNC('month', s.date)              AS spend_month,
        s.channel,
        SUM(s.spend)                             AS total_spend,
        COUNT(DISTINCT ca.customer_id)           AS new_customers,
        SUM(s.spend) / NULLIF(COUNT(DISTINCT ca.customer_id), 0)::FLOAT
                                                 AS blended_cac
    FROM ad_spend s
    LEFT JOIN cohort_acquisition ca
        ON  DATE_TRUNC('month', ca.first_order_date) = DATE_TRUNC('month', s.date)
        AND ca.acquisition_channel = s.channel
    GROUP BY DATE_TRUNC('month', s.date), s.channel
),

-- Trailing 3-month average CAC by channel (smooths month-to-month noise)
trailing_cac AS (
    SELECT
        channel,
        AVG(blended_cac) AS trailing_3mo_cac,
        SUM(new_customers) AS trailing_3mo_customers
    FROM channel_spend_acq
    WHERE spend_month >= DATEADD('month', -3, DATE_TRUNC('month', CURRENT_DATE))
    GROUP BY channel
),

-- 12-month cumulative CM per channel customer (using cohorts old enough to have M12)
channel_cm_12 AS (
    SELECT
        ca.acquisition_channel,
        ROUND(
            SUM(CASE WHEN o.mob BETWEEN 0 AND 12 THEN o.contribution_margin ELSE 0 END)
            / NULLIF(COUNT(DISTINCT ca.customer_id), 0)::FLOAT,
        2) AS cm_12mo_per_customer
    FROM cohort_acquisition ca
    LEFT JOIN orders o
        ON  o.customer_id = ca.customer_id
        AND o.mob <= 12
    -- Only include cohorts that have had 12+ months to mature
    WHERE ca.cohort_month <= DATEADD('month', -12, DATE_TRUNC('month', CURRENT_DATE))
    GROUP BY ca.acquisition_channel
),

-- 24-month cumulative CM per channel customer (cohorts old enough to have M24)
channel_cm_24 AS (
    SELECT
        ca.acquisition_channel,
        ROUND(
            SUM(CASE WHEN o.mob BETWEEN 0 AND 24 THEN o.contribution_margin ELSE 0 END)
            / NULLIF(COUNT(DISTINCT ca.customer_id), 0)::FLOAT,
        2) AS cm_24mo_per_customer,
        COUNT(DISTINCT ca.customer_id) AS customers_with_24mo_data
    FROM cohort_acquisition ca
    LEFT JOIN orders o
        ON  o.customer_id = ca.customer_id
        AND o.mob <= 24
    WHERE ca.cohort_month <= DATEADD('month', -24, DATE_TRUNC('month', CURRENT_DATE))
    GROUP BY ca.acquisition_channel
),

-- M6 survival rate by channel (leading indicator of cohort quality)
channel_m6_survival AS (
    SELECT
        ca.acquisition_channel,
        ROUND(
            COUNT(DISTINCT CASE WHEN o.mob = 6 THEN ca.customer_id END)::FLOAT
            / NULLIF(COUNT(DISTINCT ca.customer_id), 0),
        4) AS survival_m06
    FROM cohort_acquisition ca
    LEFT JOIN orders o
        ON  o.customer_id = ca.customer_id
        AND o.mob = 6
    WHERE ca.cohort_month <= DATEADD('month', -6, DATE_TRUNC('month', CURRENT_DATE))
    GROUP BY ca.acquisition_channel
),

-- Bring it all together
channel_economics AS (
    SELECT
        tc.channel,
        ROUND(tc.trailing_3mo_cac, 2)               AS trailing_3mo_cac,
        tc.trailing_3mo_customers,

        -- CM performance
        cm12.cm_12mo_per_customer,
        cm24.cm_24mo_per_customer,
        cm24.customers_with_24mo_data,

        -- Survival
        ms.survival_m06,

        -- Guardrail ratios
        ROUND(cm12.cm_12mo_per_customer / NULLIF(tc.trailing_3mo_cac, 0), 3) AS cm12_cac_ratio,
        ROUND(cm24.cm_24mo_per_customer / NULLIF(tc.trailing_3mo_cac, 0), 3) AS cm24_cac_ratio,

        -- Implied payback month (rough: CAC / monthly CM rate)
        ROUND(tc.trailing_3mo_cac / NULLIF(cm12.cm_12mo_per_customer / 12.0, 0), 1) AS approx_payback_months,

        -- Dollar headroom before hitting CAC ceiling
        -- (ceiling derived from target 24mo CM/CAC = 1.6x)
        ROUND(cm24.cm_24mo_per_customer / 1.6 - tc.trailing_3mo_cac, 2) AS cac_headroom_vs_ceiling,

        -- Investment recommendation
        CASE
            WHEN cm24.cm_24mo_per_customer / NULLIF(tc.trailing_3mo_cac, 0) >= 1.6
                 AND ms.survival_m06 >= 0.50                                     THEN 'scale'
            WHEN cm24.cm_24mo_per_customer / NULLIF(tc.trailing_3mo_cac, 0) >= 1.2
                 OR  cm24.cm_24mo_per_customer IS NULL                            THEN 'hold'
            ELSE 'cut'
        END AS recommendation,

        -- Narrative flag for the monthly report
        CASE
            WHEN cm24.cm_24mo_per_customer / NULLIF(tc.trailing_3mo_cac, 0) >= 1.8 THEN 'outperformer'
            WHEN ms.survival_m06 < 0.45                                             THEN 'retention_risk'
            WHEN tc.trailing_3mo_cac > cm24.cm_24mo_per_customer / 1.6             THEN 'above_ceiling'
            ELSE 'on_track'
        END AS performance_flag

    FROM trailing_cac tc
    LEFT JOIN channel_cm_12  cm12 ON cm12.acquisition_channel = tc.channel
    LEFT JOIN channel_cm_24  cm24 ON cm24.acquisition_channel = tc.channel
    LEFT JOIN channel_m6_survival ms ON ms.acquisition_channel = tc.channel
)

SELECT
    channel,
    trailing_3mo_cac            AS cac,
    trailing_3mo_customers      AS recent_customers,
    cm_12mo_per_customer        AS cm_12mo,
    cm_24mo_per_customer        AS cm_24mo,
    survival_m06,
    cm12_cac_ratio,
    cm24_cac_ratio,
    approx_payback_months       AS payback_mo,
    cac_headroom_vs_ceiling     AS cac_headroom,
    recommendation,
    performance_flag
FROM channel_economics
ORDER BY
    CASE recommendation WHEN 'scale' THEN 1 WHEN 'hold' THEN 2 ELSE 3 END,
    cm24_cac_ratio DESC NULLS LAST;

/*
Suggested BI dashboard refresh: run 1st of each month after order close.
Downstream: cohort_heatmap, executive_kpi_summary, finance_margin_bridge.

To extend: add creative_id or offer_id as a grouping dimension to surface
which ad creative or trial structure drives the best-quality cohorts.
*/
