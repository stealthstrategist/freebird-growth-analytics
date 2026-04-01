"""
payback_simulator.py
--------------------
Models retention-adjusted CAC payback by cohort and channel.
Operationalizes payback thinking into acquisition decisions.

Key concept — retention-adjusted payback vs simple payback:
  Simple payback = CAC / (Monthly ARPU × GM%)
  This assumes every customer stays forever. It's wrong.

  Retention-adjusted payback accounts for the probability that a customer
  is still alive at each month. A cohort with 70% M6 survival generates
  less cumulative CM than the simple formula implies.

  This model uses observed survival curves (from survival_curves.py) to
  discount monthly CM contributions by the actual fraction of customers
  still active — giving a truer picture of when the business recoups CAC.
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA    = Path(__file__).parent.parent / "data"
OUTPUTS = Path(__file__).parent.parent / "outputs"
OUTPUTS.mkdir(exist_ok=True)

# ── Load observed survival curves ──────────────────────────────────────────────

try:
    survival_df = pd.read_csv(OUTPUTS / "survival_curves.csv")
    # Use trailing 4 cohorts that have at least M6 data
    recent_survival = survival_df.dropna(subset=["survival_m06"]).tail(4)
    milestones = {
        1:  recent_survival["survival_m01"].mean(),
        3:  recent_survival["survival_m03"].mean(),
        6:  recent_survival["survival_m06"].mean(),
        12: survival_df.dropna(subset=["survival_m12"])["survival_m12"].tail(4).mean(),
    }
    # Interpolate monthly survival from milestones
    def get_survival(mob: int) -> float:
        if mob == 0:
            return 1.0
        for upper, lower in [(1, None), (3, 1), (6, 3), (12, 6)]:
            if mob <= upper or upper == 12:
                if lower is None:
                    return milestones[1] ** mob
                lo_mob, hi_mob = lower, upper
                lo_s, hi_s    = milestones[lower], milestones[upper]
                t = (mob - lo_mob) / (hi_mob - lo_mob)
                return lo_s + t * (hi_s - lo_s)
        # Beyond M12: extrapolate with observed M12 monthly churn rate
        m12_monthly_churn = 1 - (milestones[12] ** (1/12))
        return milestones[12] * ((1 - m12_monthly_churn) ** (mob - 12))
    print("Using observed survival curves from survival_curves.py")
except (FileNotFoundError, KeyError):
    # Fallback: parameterized survival curve
    def get_survival(mob: int) -> float:
        if mob == 0:
            return 1.0
        monthly_churn = [0, 0.14, 0.09, 0.07, 0.06, 0.055, 0.05] + [0.042] * 18
        s = 1.0
        for m in range(1, min(mob + 1, len(monthly_churn))):
            s *= (1 - monthly_churn[m])
        return s
    print("Using parameterized survival curve (run survival_curves.py for observed data)")

# ── Core payback model ─────────────────────────────────────────────────────────

def retention_adjusted_payback(
    cac:         float,
    monthly_arpu: float,
    gross_margin: float,
    variable_cost: float,
    horizon:     int = 24,
    label:       str = "",
) -> dict:
    """
    Returns cumulative CM by month and the payback month.
    Contribution margin per month = ARPU × (GM - VC) × survival_rate(mob)
    """
    net_cm_rate = gross_margin - variable_cost
    cumulative_cm = 0.0
    payback_month = None
    monthly_cm = []

    for mob in range(1, horizon + 1):
        survival = get_survival(mob)
        cm_this_month = monthly_arpu * net_cm_rate * survival
        cumulative_cm += cm_this_month
        monthly_cm.append({
            "mob":            mob,
            "survival_rate":  round(survival, 4),
            "cm_this_month":  round(cm_this_month, 2),
            "cumulative_cm":  round(cumulative_cm, 2),
            "cac_recovered":  round(cumulative_cm / cac, 4),
        })
        if payback_month is None and cumulative_cm >= cac:
            payback_month = mob

    return {
        "label":          label or f"CAC=${cac}, ARPU=${monthly_arpu}",
        "cac":            cac,
        "monthly_arpu":   monthly_arpu,
        "gross_margin":   gross_margin,
        "payback_month":  payback_month,
        "cm_at_12mo":     monthly_cm[11]["cumulative_cm"] if len(monthly_cm) >= 12 else None,
        "cm_at_24mo":     monthly_cm[23]["cumulative_cm"] if len(monthly_cm) >= 24 else None,
        "cm24_cac_ratio": round(monthly_cm[23]["cumulative_cm"] / cac, 3) if len(monthly_cm) >= 24 else None,
        "monthly_detail": monthly_cm,
    }


# ── Run scenarios ──────────────────────────────────────────────────────────────

GROSS_MARGIN  = 0.52
VARIABLE_COST = 0.12

SCENARIOS = [
    # (CAC, monthly_arpu, label)
    (31.2, 14.0, "Meta — current"),
    (38.5, 13.5, "Google — current"),
    (42.1, 12.8, "YouTube — current"),
    (26.5, 15.2, "Podcast — current"),
    (52.0, 10.5, "Direct mail — current"),
    (31.2, 16.5, "Meta — improved ARPU (+18%)"),
    (31.2, 14.0, "Meta — higher churn channel (illustrative)"),
]

results = []
for cac, arpu, label in SCENARIOS:
    r = retention_adjusted_payback(cac, arpu, GROSS_MARGIN, VARIABLE_COST, label=label)
    results.append({
        "scenario":       r["label"],
        "cac":            f"${r['cac']:.1f}",
        "monthly_arpu":   f"${r['monthly_arpu']:.1f}",
        "payback_month":  r["payback_month"] if r["payback_month"] else ">24",
        "12mo_cum_cm":    f"${r['cm_at_12mo']:.2f}",
        "24mo_cum_cm":    f"${r['cm_at_24mo']:.2f}",
        "cm24_cac_ratio": f"{r['cm24_cac_ratio']:.2f}×",
        "guardrail_pass": "YES" if r["cm24_cac_ratio"] and r["cm24_cac_ratio"] >= 1.6 else "NO",
    })

summary_df = pd.DataFrame(results)

print("=" * 100)
print("RETENTION-ADJUSTED PAYBACK — SCENARIO COMPARISON")
print("=" * 100)
print(summary_df.to_string(index=False))

# ── Monthly detail for base case ───────────────────────────────────────────────

base = retention_adjusted_payback(31.2, 14.0, GROSS_MARGIN, VARIABLE_COST, label="Base: Meta current")
detail_df = pd.DataFrame(base["monthly_detail"])

print(f"\n{'='*60}")
print(f"BASE CASE MONTHLY DETAIL — {base['label']}")
print(f"{'='*60}")
print(f"  CAC: ${base['cac']} | ARPU: ${base['monthly_arpu']}/mo | Payback: M{base['payback_month']}")
print()
print(detail_df[["mob", "survival_rate", "cm_this_month", "cumulative_cm", "cac_recovered"]].to_string(index=False))

# ── CAC sensitivity: what payback looks like at different CAC levels ───────────

print(f"\n{'='*60}")
print("CAC SENSITIVITY — PAYBACK MONTH AT VARIOUS CAC LEVELS")
print(f"  Fixed: ARPU=${14}, GM={GROSS_MARGIN*100:.0f}%, VC={VARIABLE_COST*100:.0f}%")
print(f"{'='*60}")

for test_cac in range(15, 65, 5):
    r = retention_adjusted_payback(test_cac, 14.0, GROSS_MARGIN, VARIABLE_COST)
    pb = r["payback_month"] if r["payback_month"] else ">24"
    ratio = r["cm24_cac_ratio"]
    flag = " ← ABOVE CEILING" if test_cac > 48 else ""
    print(f"  CAC ${test_cac:>3} | Payback M{str(pb):>3} | 24mo CM/CAC {ratio:.2f}×{flag}")

# ── Save ───────────────────────────────────────────────────────────────────────

summary_df.to_csv(OUTPUTS / "payback_scenarios.csv", index=False)
detail_df.to_csv(OUTPUTS / "payback_monthly_detail.csv", index=False)
print("\nSaved to outputs/")
