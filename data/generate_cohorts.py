"""
generate_cohorts.py
-------------------
Generates synthetic DTC subscription data that mirrors a real blade/personal care brand.
Outputs three CSVs used by all models and the dashboard:
  - customers.csv       : one row per customer with acquisition metadata
  - orders.csv          : monthly order history per customer
  - ad_spend.csv        : monthly channel spend
"""

import pandas as pd
import numpy as np
from pathlib import Path

np.random.seed(42)
OUT = Path(__file__).parent

# ── Config ────────────────────────────────────────────────────────────────────

CHANNELS = {
    "meta":        {"share": 0.42, "base_cac": 31.2, "cac_noise": 5.0, "quality": 1.05},
    "google":      {"share": 0.18, "base_cac": 38.5, "cac_noise": 6.0, "quality": 0.97},
    "youtube":     {"share": 0.10, "base_cac": 42.1, "cac_noise": 7.0, "quality": 0.90},
    "tiktok":      {"share": 0.08, "base_cac": 29.8, "cac_noise": 5.5, "quality": 0.95},
    "podcast":     {"share": 0.07, "base_cac": 26.5, "cac_noise": 4.0, "quality": 1.12},
    "direct_mail": {"share": 0.05, "base_cac": 52.0, "cac_noise": 9.0, "quality": 0.82},
    "affiliate":   {"share": 0.06, "base_cac": 22.8, "cac_noise": 4.5, "quality": 0.88},
    "organic":     {"share": 0.04, "base_cac": 8.0,  "cac_noise": 2.0, "quality": 1.20},
}

# Monthly cohort sizes: Q1-2022 through Q2-2024
COHORT_SCHEDULE = {
    "2022-01": 4100, "2022-02": 4000, "2022-03": 4300,
    "2022-04": 4600, "2022-05": 4800, "2022-06": 4700,
    "2022-07": 5100, "2022-08": 5300, "2022-09": 5400,
    "2022-10": 5900, "2022-11": 6500, "2022-12": 5800,
    "2023-01": 6300, "2023-02": 6400, "2023-03": 6800,
    "2023-04": 6900, "2023-05": 7100, "2023-06": 7000,
    "2023-07": 7600, "2023-08": 7900, "2023-09": 7900,
    "2023-10": 8500, "2023-11": 9200, "2023-12": 8300,
    "2024-01": 9000, "2024-02": 9400, "2024-03": 9100,
    "2024-04": 9600, "2024-05": 9400,
}

# Monthly churn hazard by month-on-book — improves slightly each cohort year
def churn_hazard(mob: int, cohort_year: int) -> float:
    base = [0, 0.14, 0.09, 0.07, 0.06, 0.055, 0.05,
            0.045, 0.042, 0.040, 0.038, 0.036, 0.034]
    improvement = {2022: 0.0, 2023: -0.008, 2024: -0.015}
    idx = min(mob, len(base) - 1)
    h = base[idx] + improvement.get(cohort_year, 0)
    return max(h, 0.025)

GROSS_MARGIN   = 0.52   # blade/hardware blended GM
VARIABLE_COST  = 0.12   # fulfilment, returns, CC fees as % of revenue
REFUND_RATE    = 0.028  # subscription refund rate

# ── Build customers ────────────────────────────────────────────────────────────

print("Building customers...")
customers = []
cust_id = 1

for cohort_ym, n in COHORT_SCHEDULE.items():
    cohort_dt = pd.Timestamp(cohort_ym + "-01")
    year = cohort_dt.year

    ch_names = list(CHANNELS.keys())
    ch_shares = [CHANNELS[c]["share"] for c in ch_names]
    ch_idx = np.random.choice(len(ch_names), size=n, p=ch_shares)

    for i in range(n):
        ch = ch_names[ch_idx[i]]
        cfg = CHANNELS[ch]
        cac = max(8.0, np.random.normal(cfg["base_cac"], cfg["cac_noise"]))
        # AOV: base $29 + noise; quality multiplier affects repeat AOV
        aov = max(18.0, np.random.normal(29.0, 4.0)) * cfg["quality"]
        customers.append({
            "customer_id":    cust_id,
            "cohort_month":   cohort_ym,
            "cohort_year":    year,
            "acquisition_dt": cohort_dt + pd.Timedelta(days=int(np.random.uniform(0, 28))),
            "channel":        ch,
            "cac":            round(cac, 2),
            "first_aov":      round(aov, 2),
        })
        cust_id += 1

customers_df = pd.DataFrame(customers)
print(f"  {len(customers_df):,} customers across {len(COHORT_SCHEDULE)} cohorts")

# ── Build orders (month-by-month survival) ─────────────────────────────────────

print("Simulating subscription orders...")
orders = []
SIM_END = pd.Timestamp("2024-06-30")

for _, row in customers_df.iterrows():
    cid   = row["customer_id"]
    acq   = row["acquisition_dt"]
    yr    = row["cohort_year"]
    aov   = row["first_aov"]
    # First order
    orders.append({
        "customer_id": cid,
        "order_date":  acq,
        "mob":         0,
        "aov":         round(aov, 2),
        "is_refund":   int(np.random.random() < REFUND_RATE),
    })
    alive = True
    for mob in range(1, 25):
        order_dt = acq + pd.DateOffset(months=mob)
        if order_dt > SIM_END:
            break
        if not alive:
            break
        h = churn_hazard(mob, yr)
        if np.random.random() < h:
            alive = False
            break
        # AOV drifts slightly upward with tenure (upsell/refill expansion)
        repeat_aov = aov * (1 + 0.01 * mob) * np.random.normal(1.0, 0.05)
        orders.append({
            "customer_id": cid,
            "order_date":  order_dt,
            "mob":         mob,
            "aov":         round(max(10.0, repeat_aov), 2),
            "is_refund":   int(np.random.random() < REFUND_RATE),
        })

orders_df = pd.DataFrame(orders)
print(f"  {len(orders_df):,} order records")

# ── Build ad spend ─────────────────────────────────────────────────────────────

print("Building ad spend...")
spend_rows = []
months = list(COHORT_SCHEDULE.keys())
total_spend_base = 85_000  # monthly starting spend, grows over time

for i, ym in enumerate(months):
    growth = 1 + 0.025 * i  # ~3% MoM growth in total spend
    total = total_spend_base * growth
    for ch, cfg in CHANNELS.items():
        if ch == "organic":
            continue
        spend_rows.append({
            "month":   ym,
            "channel": ch,
            "spend":   round(total * cfg["share"] * np.random.normal(1.0, 0.04), 0),
        })

spend_df = pd.DataFrame(spend_rows)

# ── Compute contribution margin columns on orders ─────────────────────────────

orders_df["net_revenue"]    = orders_df["aov"] * (1 - orders_df["is_refund"])
orders_df["gross_margin"]   = orders_df["net_revenue"] * GROSS_MARGIN
orders_df["variable_cost"]  = orders_df["net_revenue"] * VARIABLE_COST
orders_df["contribution_margin"] = orders_df["gross_margin"] - orders_df["variable_cost"]

# ── Save ──────────────────────────────────────────────────────────────────────

customers_df.to_csv(OUT / "customers.csv", index=False)
orders_df.to_csv(OUT / "orders.csv", index=False)
spend_df.to_csv(OUT / "ad_spend.csv", index=False)

print("\nSaved:")
print(f"  data/customers.csv  — {len(customers_df):,} rows")
print(f"  data/orders.csv     — {len(orders_df):,} rows")
print(f"  data/ad_spend.csv   — {len(spend_df):,} rows")
print("\nDone. Run models/ scripts next.")
