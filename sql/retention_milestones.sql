/*
retention_milestones.sql
========================
Computes survival rates at key retention milestones (M1, M3, M6, M12, M24)
for each acquisition cohort × channel combination.

Why survival rate, not retention rate:
  Retention rate (active this month / active last month) compounds in ways
  that make cross-cohort comparison misleading. A cohort that churns 10% in M1
  and 5% in M2 has a different M2 survival (90% × 95% = 85.5%) than one
  that churns 5% in M1 and 10% in M2 (95% × 90% = 85.5%) — identical, but
  the monthly retention rates look different.

  Survival rate = active at month N / original cohort size. No ambiguity.

Eligibility filter:
  A cohort is only included at a milestone if enough calendar time has
  passed for that milestone to be observable. A Feb-2024 cohort cannot
  have a M12 survival rate in Nov-2024; it would be premature and misleading.
*/

WITH

-- Base: one row per customer × MOB (month on book)
-- Assumes orders table has customer_id, order_date, mob columns
cohort_base AS (
    SELECT
        ca.customer_id,
        ca.cohort_month,
        ca.acquisition_channel,
        ca.cac,
        o.mob,
        o.contribution_margin
    FROM cohort_acquisition ca          -- from cohort_acquisition.sql
    LEFT JOIN orders o
        ON  o.customer_id = ca.customer_id
        AND o.mob         <= 24
),

-- Cohort size: denominator for survival calculations
cohort_size AS (
    SELECT
        cohort_month,
        acquisition_channel,
        COUNT(DISTINCT customer_id) AS n_customers
    FROM cohort_acquisition
    GROUP BY cohort_month, acquisition_channel
),

-- Customers active at each milestone month
-- "Active" = placed at least one order at exactly that MOB
active_at AS (
    SELECT
        cohort_month,
        acquisition_channel,
        mob,
        COUNT(DISTINCT customer_id) AS n_active
    FROM cohort_base
    WHERE mob IN (1, 3, 6, 9, 12, 18, 24)
    GROUP BY cohort_month, acquisition_channel, mob
),

-- Pivot milestones into columns
pivoted AS (
    SELECT
        cs.cohort_month,
        cs.acquisition_channel,
        cs.n_customers,

        -- Survival rates (nulled out if cohort is too young)
        CASE WHEN cs.cohort_month <= DATEADD('month', -1,  CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 1  THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m01,
        CASE WHEN cs.cohort_month <= DATEADD('month', -3,  CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 3  THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m03,
        CASE WHEN cs.cohort_month <= DATEADD('month', -6,  CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 6  THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m06,
        CASE WHEN cs.cohort_month <= DATEADD('month', -9,  CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 9  THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m09,
        CASE WHEN cs.cohort_month <= DATEADD('month', -12, CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 12 THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m12,
        CASE WHEN cs.cohort_month <= DATEADD('month', -18, CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 18 THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m18,
        CASE WHEN cs.cohort_month <= DATEADD('month', -24, CURRENT_DATE)
             THEN ROUND(MAX(CASE WHEN aa.mob = 24 THEN aa.n_active END)::FLOAT / cs.n_customers, 4) END AS survival_m24

    FROM cohort_size cs
    LEFT JOIN active_at aa
        ON  aa.cohort_month        = cs.cohort_month
        AND aa.acquisition_channel = cs.acquisition_channel
    GROUP BY cs.cohort_month, cs.acquisition_channel, cs.n_customers
),

-- Add cumulative CM per customer at each milestone
cohort_cm AS (
    SELECT
        cohort_month,
        acquisition_channel,
        ROUND(SUM(CASE WHEN mob <= 12 THEN contribution_margin ELSE 0 END)
              / COUNT(DISTINCT customer_id), 2)  AS cm_12mo_per_customer,
        ROUND(SUM(CASE WHEN mob <= 24 THEN contribution_margin ELSE 0 END)
              / COUNT(DISTINCT customer_id), 2)  AS cm_24mo_per_customer
    FROM cohort_base
    GROUP BY cohort_month, acquisition_channel
),

-- Final join
final AS (
    SELECT
        p.*,
        cm.cm_12mo_per_customer,
        cm.cm_24mo_per_customer,
        avg_cac.avg_cac,

        -- Guardrail metrics
        ROUND(cm.cm_12mo_per_customer / NULLIF(avg_cac.avg_cac, 0), 3) AS cm12_cac_ratio,
        ROUND(cm.cm_24mo_per_customer / NULLIF(avg_cac.avg_cac, 0), 3) AS cm24_cac_ratio,

        -- Scale / Hold / Cut recommendation
        CASE
            WHEN cm.cm_24mo_per_customer / NULLIF(avg_cac.avg_cac, 0) >= 1.6 THEN 'scale'
            WHEN cm.cm_24mo_per_customer / NULLIF(avg_cac.avg_cac, 0) >= 1.2 THEN 'hold'
            WHEN cm.cm_24mo_per_customer IS NULL                               THEN 'monitor'
            ELSE 'cut'
        END AS recommendation

    FROM pivoted p
    LEFT JOIN cohort_cm cm
        ON  cm.cohort_month        = p.cohort_month
        AND cm.acquisition_channel = p.acquisition_channel
    LEFT JOIN (
        SELECT cohort_month, acquisition_channel, AVG(cac) AS avg_cac
        FROM cohort_acquisition
        GROUP BY cohort_month, acquisition_channel
    ) avg_cac
        ON  avg_cac.cohort_month        = p.cohort_month
        AND avg_cac.acquisition_channel = p.acquisition_channel
)

SELECT *
FROM final
ORDER BY cohort_month, acquisition_channel;
