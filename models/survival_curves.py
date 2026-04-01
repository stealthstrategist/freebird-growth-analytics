"""
survival_curves.py
------------------
Builds subscription survival curves and retention diagnostics by cohort.
Identifies key churn inflection points and flags cohorts with degraded retention.

Outputs:
  - Month-by-month survival rates per cohort
  - Retention milestone table (M1, M3, M6, M12, M24)
  - Churn cliff detection (months with outsized hazard)
  - Cohort quality flag: does this cohort's retention profile predict
    above or below median 24-mo CM?

Design note on survival vs retention rate:
  Retention rate (% still active vs prior month) masks compounding churn.
  Survival rate (% of original cohort still active at month N) is the
  correct metric for comparing cohort quality across horizons.
  A cohort with 90% M1 retention can still be poor quality if M3 is 65%.
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA    = Path(__file__).parent.parent / "data"
OUTPUTS = Path(__file__).parent.parent / "outputs"
OUTPUTS.mkdir(exist_ok=True)

customers = pd.read_csv(DATA / "customers.csv", parse_dates=["acquisition_dt"])
orders    = pd.read_csv(DATA / "orders.csv",    parse_dates=["order_date"])

# ── Compute survival at each MOB per cohort ────────────────────────────────────

# Max MOB observed per customer (= last month they ordered)
max_mob = orders.groupby("customer_id")["mob"].max().reset_index().rename(columns={"mob": "max_mob"})
df = customers.merge(max_mob, on="customer_id")

MILESTONES = [1, 2, 3, 6, 9, 12, 18, 24]

def survival_at(cohort_df: pd.DataFrame, mob: int) -> float:
    """Fraction of cohort still active at month mob (had an order at mob)."""
    eligible = cohort_df[cohort_df["cohort_age_months"] >= mob]
    if len(eligible) == 0:
        return np.nan
    survived = (eligible["max_mob"] >= mob).sum()
    return survived / len(eligible)

# Add cohort age (months since cohort's first possible M24 point)
SIM_END = pd.Timestamp("2024-06-30")
df["cohort_dt"] = pd.to_datetime(df["cohort_month"])
df["cohort_age_months"] = ((SIM_END - df["cohort_dt"]).dt.days / 30.44).astype(int)

# Compute survival table
records = []
for cohort, grp in df.groupby("cohort_month"):
    row = {"cohort_month": cohort, "cohort_size": len(grp)}
    for mob in MILESTONES:
        row[f"survival_m{mob:02d}"] = round(survival_at(grp, mob), 4) if grp["cohort_age_months"].iloc[0] >= mob else np.nan
    records.append(row)

survival_df = pd.DataFrame(records).sort_values("cohort_month")

# ── Cohort quality flag ────────────────────────────────────────────────────────
# Use M6 survival as early predictor of long-run quality (high correlation with 24-mo CM)

median_m6 = survival_df["survival_m06"].median()
survival_df["quality_flag"] = survival_df["survival_m06"].apply(
    lambda s: "above_median" if pd.notna(s) and s > median_m6 else ("below_median" if pd.notna(s) else "insufficient_data")
)

# ── Year-over-year retention milestone comparison ──────────────────────────────

yoy = []
for year in [2022, 2023, 2024]:
    cohorts_in_year = survival_df[survival_df["cohort_month"].str.startswith(str(year))]
    row = {"cohort_year": year}
    for mob in MILESTONES:
        col = f"survival_m{mob:02d}"
        vals = cohorts_in_year[col].dropna()
        row[col] = round(vals.mean(), 4) if len(vals) > 0 else np.nan
    yoy.append(row)

yoy_df = pd.DataFrame(yoy)

# ── Churn cliff detection ──────────────────────────────────────────────────────
# Identify months where the marginal hazard is unusually high across cohorts

monthly_hazard = []
for mob in range(1, 25):
    prev_mob = mob - 1
    prev_col = f"survival_m{prev_mob:02d}" if prev_mob > 0 else None
    curr_col = f"survival_m{mob:02d}"

    if prev_col and prev_col in survival_df.columns and curr_col in survival_df.columns:
        valid = survival_df[[prev_col, curr_col]].dropna()
        if len(valid) >= 3:
            hazard = 1 - (valid[curr_col] / valid[prev_col])
            monthly_hazard.append({
                "mob":           mob,
                "avg_hazard":    round(hazard.mean(), 4),
                "is_cliff":      hazard.mean() > 0.08,  # flag months > 8% marginal churn
            })

hazard_df = pd.DataFrame(monthly_hazard)

# ── Print results ──────────────────────────────────────────────────────────────

pd.set_option("display.float_format", "{:.4f}".format)

print("=" * 90)
print("SURVIVAL CURVE SUMMARY — KEY MILESTONES (% of original cohort active)")
print("=" * 90)
cols = ["cohort_month", "cohort_size", "survival_m01", "survival_m03",
        "survival_m06", "survival_m12", "survival_m24", "quality_flag"]
print(survival_df[cols].to_string(index=False))

print("\n" + "=" * 90)
print("YEAR-OVER-YEAR RETENTION AT KEY MILESTONES")
print("=" * 90)
print(yoy_df.to_string(index=False))

print("\n" + "=" * 90)
print("CHURN CLIFF DETECTION (months with >8% marginal hazard)")
print("=" * 90)
cliffs = hazard_df[hazard_df["is_cliff"]]
if len(cliffs):
    print(cliffs.to_string(index=False))
    print(f"\n  Action: Investigate onboarding, billing cadence, and product experience")
    print(f"  at months {', '.join(str(m) for m in cliffs['mob'].tolist())} to address structural churn drivers.")
else:
    print("  No major churn cliffs detected.")

# ── Save ───────────────────────────────────────────────────────────────────────

survival_df.to_csv(OUTPUTS / "survival_curves.csv", index=False)
yoy_df.to_csv(OUTPUTS / "yoy_retention_milestones.csv", index=False)
hazard_df.to_csv(OUTPUTS / "monthly_hazard_rates.csv", index=False)
print("\nSaved to outputs/")
