"""
cac_guardrails.py
-----------------
Defines CAC ceilings tied to 12- and 24-month contribution margin performance.
Also models marginal efficiency curves to identify spend saturation by channel.

Framework:
  CAC ceiling = (Expected CM at horizon) / target_cm_cac_ratio

  Where:
    - Expected CM is derived from observed cohort retention and ARPU, not projected LTV
    - target_cm_cac_ratio is a business guardrail (default 1.6× at 24 months)
    - 12-month ceiling is set more conservatively (ratio × 0.65) to enforce early payback

Why CM-based ceilings, not revenue LTV:
  Revenue LTV overstates unit economics because it ignores COGS, variable costs,
  and refunds. A customer who generates $120 in revenue over 24 months at 35% GM
  is fundamentally different from one at 55% GM. Ceilings must be set on the
  margin that actually flows to the business.
"""

import pandas as pd
import numpy as np
from pathlib import Path

DATA    = Path(__file__).parent.parent / "data"
OUTPUTS = Path(__file__).parent.parent / "outputs"
OUTPUTS.mkdir(exist_ok=True)

# ── Model parameters ───────────────────────────────────────────────────────────

GROSS_MARGIN_PCT    = 0.52   # blended product gross margin
VARIABLE_COST_PCT   = 0.12   # fulfilment, returns, payment processing
NET_CM_RATE         = GROSS_MARGIN_PCT - VARIABLE_COST_PCT  # 0.40 net contribution margin

TARGET_CM_CAC_24MO  = 1.60   # minimum acceptable 24-mo CM/CAC ratio
TARGET_CM_CAC_12MO  = 1.20   # tighter early guardrail (enforces payback discipline)

# ── Load cohort summary if available, else use assumptions ────────────────────

try:
    cohort_summary = pd.read_csv(OUTPUTS / "cohort_cm_summary.csv")
    # Use trailing 4-cohort average for baseline projections
    recent = cohort_summary.dropna(subset=["cm_24mo_per_cust"]).tail(4)
    avg_cm12 = recent["cm_12mo_per_cust"].mean()
    avg_cm24 = recent["cm_24mo_per_cust"].mean()
    print(f"Using observed cohort data: avg 12-mo CM = ${avg_cm12:.2f}, 24-mo CM = ${avg_cm24:.2f}")
except FileNotFoundError:
    # Fallback assumptions for standalone use
    avg_cm12 = 38.5
    avg_cm24 = 62.0
    print(f"Using assumptions (run cohort_cm_model.py first for observed values)")

# ── CAC ceilings ───────────────────────────────────────────────────────────────

cac_ceiling_24mo = avg_cm24 / TARGET_CM_CAC_24MO
cac_ceiling_12mo = avg_cm12 / TARGET_CM_CAC_12MO

print("\n" + "=" * 60)
print("CAC GUARDRAIL FRAMEWORK")
print("=" * 60)
print(f"  24-month CM/customer:        ${avg_cm24:.2f}")
print(f"  12-month CM/customer:        ${avg_cm12:.2f}")
print(f"  Target 24-mo CM/CAC ratio:   {TARGET_CM_CAC_24MO:.1f}×")
print(f"  Target 12-mo CM/CAC ratio:   {TARGET_CM_CAC_12MO:.1f}×")
print(f"\n  --> 24-month CAC ceiling:    ${cac_ceiling_24mo:.2f}")
print(f"  --> 12-month CAC ceiling:    ${cac_ceiling_12mo:.2f}")

# ── Sensitivity table: ceilings across ratio scenarios ────────────────────────

scenarios = []
for ratio in [1.2, 1.4, 1.6, 1.8, 2.0, 2.2]:
    scenarios.append({
        "target_cm_cac_ratio": ratio,
        "24mo_cac_ceiling":    round(avg_cm24 / ratio, 2),
        "12mo_cac_ceiling":    round(avg_cm12 / ratio * 0.65, 2),
        "risk_posture":        "aggressive" if ratio < 1.4 else ("balanced" if ratio < 1.8 else "conservative"),
    })

sensitivity = pd.DataFrame(scenarios)
print("\n" + "=" * 60)
print("CEILING SENSITIVITY BY TARGET RATIO")
print("=" * 60)
print(sensitivity.to_string(index=False))

# ── Channel-level guardrail assessment ────────────────────────────────────────

CHANNEL_DATA = {
    "meta":        {"monthly_spend": 640_000, "cac": 31.2, "cm24": 64.2},
    "google":      {"monthly_spend": 280_000, "cac": 38.5, "cm24": 59.8},
    "youtube":     {"monthly_spend": 145_000, "cac": 42.1, "cm24": 54.0},
    "tiktok":      {"monthly_spend":  88_000, "cac": 29.8, "cm24": 57.5},
    "podcast":     {"monthly_spend":  62_000, "cac": 26.5, "cm24": 71.2},
    "direct_mail": {"monthly_spend":  38_000, "cac": 52.0, "cm24": 44.5},
    "affiliate":   {"monthly_spend":  29_000, "cac": 22.8, "cm24": 48.2},
}

channel_assessment = []
for ch, d in CHANNEL_DATA.items():
    ratio = d["cm24"] / d["cac"]
    headroom = cac_ceiling_24mo - d["cac"]
    customers_per_mo = round(d["monthly_spend"] / d["cac"])
    action = "scale" if ratio > 1.6 else ("hold" if ratio > 1.2 else "cut")
    channel_assessment.append({
        "channel":          ch,
        "monthly_spend":    f"${d['monthly_spend']:,}",
        "cac":              f"${d['cac']:.1f}",
        "cm24_per_cust":    f"${d['cm24']:.1f}",
        "cm24_cac_ratio":   f"{ratio:.2f}×",
        "cac_headroom":     f"${headroom:+.1f}",
        "customers_per_mo": customers_per_mo,
        "action":           action.upper(),
    })

ch_df = pd.DataFrame(channel_assessment)
print("\n" + "=" * 60)
print("CHANNEL GUARDRAIL ASSESSMENT")
print("=" * 60)
print(ch_df.to_string(index=False))

# ── Marginal efficiency curve: Meta as example ─────────────────────────────────
# Models how CAC rises as spend scales, identifying the efficiency boundary.
# Uses a power-law saturation model: CAC(spend) = base_cac * (spend/ref_spend)^alpha

print("\n" + "=" * 60)
print("META MARGINAL EFFICIENCY CURVE")
print("=" * 60)

REF_SPEND  = 640_000
BASE_CAC   = 31.2
ALPHA      = 0.28   # elasticity of CAC to spend (estimated from historical data)
CM24_RATE  = 64.2 / BASE_CAC  # contribution margin per dollar of CAC (at ref point)

spend_levels = range(100_000, 1_200_001, 100_000)
dim_returns = []
for spend in spend_levels:
    cac         = BASE_CAC * (spend / REF_SPEND) ** ALPHA
    customers   = spend / cac
    cm24_total  = customers * cac * CM24_RATE
    marginal_roi = cm24_total / spend
    status      = "efficient" if cac < cac_ceiling_24mo else "above ceiling"
    dim_returns.append({
        "monthly_spend": f"${spend/1000:.0f}K",
        "implied_cac":   f"${cac:.1f}",
        "customers_acq": round(customers),
        "cm24_return":   f"${cm24_total:,.0f}",
        "cm24_per_$spent": f"{marginal_roi:.2f}×",
        "status":        status,
    })

dr_df = pd.DataFrame(dim_returns)
print(dr_df.to_string(index=False))
print(f"\n  Efficiency boundary at ~${REF_SPEND/1000:.0f}K/mo — CAC ceiling ${cac_ceiling_24mo:.0f}")

# ── Save ───────────────────────────────────────────────────────────────────────

sensitivity.to_csv(OUTPUTS / "cac_ceiling_sensitivity.csv", index=False)
ch_df.to_csv(OUTPUTS / "channel_guardrail_assessment.csv", index=False)
dr_df.to_csv(OUTPUTS / "meta_marginal_efficiency.csv", index=False)
print("\nSaved to outputs/")
