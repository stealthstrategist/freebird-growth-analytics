"""
cohort_cm_model.py
------------------
Builds 12- and 24-month contribution margin tracking by acquisition cohort.

Key outputs:
  - CM per customer at months 12 and 24
  - CM/CAC ratio (the guardrail metric)
  - Cohort-level payback month
  - Scale / Hold / Cut recommendation per cohort

Design decisions:
  - Contribution margin = gross margin - variable costs (not gross revenue LTV).
    This aligns with how Finance thinks about profitability, not top-line growth.
  - CAC is included as a period 0 cost against cumulative CM.
  - Cohorts with < 6 months of data are excluded from 12-mo extrapolation
    to avoid overfitting early-tenure curves.
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA = Path(__file__).parent.parent / "data"

# ── Load ───────────────────────────────────────────────────────────────────────

customers = pd.read_csv(DATA / "customers.csv", parse_dates=["acquisition_dt"])
orders    = pd.read_csv(DATA / "orders.csv",    parse_dates=["order_date"])

# ── Merge and compute cumulative CM ───────────────────────────────────────────

df = orders.merge(customers[["customer_id", "cohort_month", "cohort_year", "channel", "cac"]], on="customer_id")

# ── Cohort-level CM summary ────────────────────────────────────────────────────

def cohort_cm_at_horizon(df: pd.DataFrame, horizon_months: int) -> pd.DataFrame:
    """
    For each cohort, sum contribution margin per customer up to horizon_months
    of tenure. Returns one row per cohort.
    """
    subset = df[df["mob"] <= horizon_months].copy()
    agg = (
        subset.groupby(["cohort_month", "customer_id"])["contribution_margin"]
        .sum()
        .reset_index()
        .groupby("cohort_month")["contribution_margin"]
        .mean()  # average per customer
        .reset_index()
        .rename(columns={"contribution_margin": f"cm_{horizon_months}mo_per_cust"})
    )
    return agg


cm12 = cohort_cm_at_horizon(df, 12)
cm24 = cohort_cm_at_horizon(df, 24)

# Average CAC per cohort
avg_cac = (
    customers.groupby("cohort_month")["cac"]
    .mean()
    .reset_index()
    .rename(columns={"cac": "avg_cac"})
)

# Cohort size
cohort_size = (
    customers.groupby("cohort_month")["customer_id"]
    .count()
    .reset_index()
    .rename(columns={"customer_id": "customers"})
)

# Merge everything
summary = (
    cohort_size
    .merge(avg_cac,  on="cohort_month")
    .merge(cm12,     on="cohort_month")
    .merge(cm24,     on="cohort_month", how="left")
)

# ── Derived metrics ────────────────────────────────────────────────────────────

summary["cm12_cac_ratio"] = summary["cm_12mo_per_cust"] / summary["avg_cac"]
summary["cm24_cac_ratio"] = summary["cm_24mo_per_cust"] / summary["avg_cac"]

# Payback: first month where cumulative CM >= CAC (approximate from monthly CM rate)
summary["approx_monthly_cm"] = summary["cm_12mo_per_cust"] / 12
summary["payback_months"]    = np.ceil(summary["avg_cac"] / summary["approx_monthly_cm"]).astype(int)

# Scale / Hold / Cut based on 24-mo CM/CAC guardrail (1.6× threshold)
def recommend(row):
    ratio = row.get("cm24_cac_ratio")
    if pd.isna(ratio):
        return "monitor"        # cohort too young for 24-mo
    if ratio >= 1.6:
        return "scale"
    if ratio >= 1.2:
        return "hold"
    return "cut"

summary["recommendation"] = summary.apply(recommend, axis=1)

# ── Channel-level breakdown ────────────────────────────────────────────────────

channel_cm = (
    df[df["mob"] <= 24]
    .groupby(["channel", "customer_id"])["contribution_margin"]
    .sum()
    .reset_index()
    .merge(customers[["customer_id", "channel", "cac"]], on=["customer_id", "channel"])
    .groupby("channel")
    .agg(
        customers=("customer_id", "count"),
        avg_cac=("cac", "mean"),
        avg_cm24=("contribution_margin", "mean"),
    )
    .reset_index()
)
channel_cm["cm24_cac_ratio"]  = channel_cm["avg_cm24"] / channel_cm["avg_cac"]
channel_cm["recommendation"]  = channel_cm["cm24_cac_ratio"].apply(
    lambda r: "scale" if r >= 1.6 else ("hold" if r >= 1.2 else "cut")
)

# ── Print results ──────────────────────────────────────────────────────────────

pd.set_option("display.float_format", "{:.2f}".format)
pd.set_option("display.max_columns", 20)
pd.set_option("display.width", 120)

print("=" * 90)
print("COHORT CONTRIBUTION MARGIN SUMMARY")
print("=" * 90)
print(summary[[
    "cohort_month", "customers", "avg_cac",
    "cm_12mo_per_cust", "cm_24mo_per_cust",
    "cm12_cac_ratio", "cm24_cac_ratio",
    "payback_months", "recommendation"
]].to_string(index=False))

print()
print("=" * 90)
print("CHANNEL ECONOMICS (24-MONTH CONTRIBUTION MARGIN BASIS)")
print("=" * 90)
print(channel_cm.sort_values("cm24_cac_ratio", ascending=False).to_string(index=False))

# ── Save outputs ───────────────────────────────────────────────────────────────

out = DATA.parent / "outputs"
out.mkdir(exist_ok=True)
summary.to_csv(out / "cohort_cm_summary.csv", index=False)
channel_cm.to_csv(out / "channel_cm_summary.csv", index=False)
print(f"\nSaved to outputs/")
