"""
dashboard/app.py
----------------
Interactive Streamlit dashboard for the DTC Cohort & CAC Intelligence System.

Run:
    streamlit run dashboard/app.py

Requires: streamlit, pandas, numpy, plotly, pathlib
    pip install streamlit plotly pandas numpy
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import plotly.express as px
from pathlib import Path
import sys

# ── Path setup ─────────────────────────────────────────────────────────────────

ROOT    = Path(__file__).parent.parent
DATA    = ROOT / "data"
OUTPUTS = ROOT / "outputs"

sys.path.insert(0, str(ROOT / "models"))

# ── Page config ────────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="DTC Growth Analytics — Cohort & CAC System",
    page_icon="📊",
    layout="wide",
)

st.title("DTC Growth Analytics — Cohort & CAC Intelligence System")
st.caption("Simulated dataset · Subscription blade brand · 2022–2024 acquisition cohorts")

# ── Load / generate data ───────────────────────────────────────────────────────

@st.cache_data
def load_data():
    # If outputs exist, use them. Otherwise generate on the fly.
    if not (OUTPUTS / "cohort_cm_summary.csv").exists():
        st.info("Generating synthetic data for the first time...")
        import subprocess
        subprocess.run(["python", str(DATA / "generate_cohorts.py")], check=True)
        subprocess.run(["python", str(ROOT / "models" / "cohort_cm_model.py")], check=True)
        subprocess.run(["python", str(ROOT / "models" / "survival_curves.py")], check=True)
        subprocess.run(["python", str(ROOT / "models" / "payback_simulator.py")], check=True)

    cohort     = pd.read_csv(OUTPUTS / "cohort_cm_summary.csv")
    channel    = pd.read_csv(OUTPUTS / "channel_cm_summary.csv")
    survival   = pd.read_csv(OUTPUTS / "survival_curves.csv")
    yoy        = pd.read_csv(OUTPUTS / "yoy_retention_milestones.csv")
    payback    = pd.read_csv(OUTPUTS / "payback_scenarios.csv")
    hazard     = pd.read_csv(OUTPUTS / "monthly_hazard_rates.csv")
    return cohort, channel, survival, yoy, payback, hazard

try:
    cohort_df, channel_df, survival_df, yoy_df, payback_df, hazard_df = load_data()
    data_loaded = True
except Exception as e:
    st.error(f"Could not load data. Run `python data/generate_cohorts.py` first.\n\n{e}")
    data_loaded = False

if not data_loaded:
    st.stop()

# ── Tabs ───────────────────────────────────────────────────────────────────────

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📈 Cohort CM", "🎯 CAC Guardrails", "📉 Survival Curves", "📡 Channel Economics", "⚙️ Payback Simulator"
])

# ─────────────────────────────────────────────────────────────────────────────
# TAB 1: COHORT CONTRIBUTION MARGIN
# ─────────────────────────────────────────────────────────────────────────────
with tab1:

    recent = cohort_df.dropna(subset=["cm_24mo_per_cust"]).tail(4)
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Avg 12-mo CM/customer", f"${recent['cm_12mo_per_cust'].mean():.2f}")
    col2.metric("Avg 24-mo CM/customer", f"${recent['cm_24mo_per_cust'].mean():.2f}")
    col3.metric("Blended CAC",           f"${cohort_df['avg_cac'].tail(4).mean():.2f}")
    col4.metric("Avg 24-mo CM/CAC",      f"{recent['cm24_cac_ratio'].mean():.2f}×")

    st.subheader("12 & 24-month contribution margin per acquisition cohort")

    fig = go.Figure()
    fig.add_bar(x=cohort_df["cohort_month"], y=cohort_df["cm_12mo_per_cust"],
                name="12-mo CM", marker_color="#2196F3")
    fig.add_bar(x=cohort_df["cohort_month"], y=cohort_df["cm_24mo_per_cust"],
                name="24-mo CM", marker_color="#4CAF50")
    fig.add_scatter(x=cohort_df["cohort_month"], y=cohort_df["avg_cac"],
                    name="Avg CAC", mode="lines+markers", line=dict(color="#F44336", width=2))
    fig.update_layout(barmode="group", height=380, xaxis_tickangle=-45,
                      legend=dict(orientation="h", y=1.1),
                      yaxis_title="$ per customer", xaxis_title="Cohort month")
    st.plotly_chart(fig, use_container_width=True)

    st.subheader("Cohort detail table")
    display = cohort_df[[
        "cohort_month", "customers", "avg_cac", "cm_12mo_per_cust",
        "cm_24mo_per_cust", "cm12_cac_ratio", "cm24_cac_ratio", "payback_months", "recommendation"
    ]].copy()
    display = display.rename(columns={
        "cm_12mo_per_cust": "12-mo CM", "cm_24mo_per_cust": "24-mo CM",
        "cm12_cac_ratio": "12mo CM/CAC", "cm24_cac_ratio": "24mo CM/CAC",
    })

    def color_recommendation(val):
        colors = {"scale": "background-color: #e8f5e9", "hold": "background-color: #fff8e1",
                  "cut": "background-color: #ffebee", "monitor": "background-color: #f5f5f5"}
        return colors.get(val, "")

    st.dataframe(
        display.style.map(color_recommendation, subset=["recommendation"])
               .format({"avg_cac": "${:.2f}", "12-mo CM": "${:.2f}", "24-mo CM": "${:.2f}",
                        "12mo CM/CAC": "{:.2f}×", "24mo CM/CAC": "{:.2f}×"}),
        use_container_width=True, hide_index=True
    )

# ─────────────────────────────────────────────────────────────────────────────
# TAB 2: CAC GUARDRAILS
# ─────────────────────────────────────────────────────────────────────────────
with tab2:

    st.subheader("CAC ceiling calculator")
    st.caption("Adjust inputs to model ceilings tied to contribution margin, not revenue LTV.")

    col_a, col_b = st.columns([1, 1])
    with col_a:
        gm_pct = st.slider("Gross margin %", 30, 70, 52, 1, key="gm_slider_payback") / 100
        vc_pct = st.slider("Variable cost %", 5, 25, 12, 1, key="vc_slider_1") / 100
        rev_24    = st.slider("Avg 24-mo revenue/customer ($)", 60, 180, 120, 5)
        target_r  = st.slider("Target 24-mo CM/CAC ratio",  1.2, 2.5, 1.6, 0.1)

        cm24    = rev_24 * gm_pct * (1 - vc_pct / gm_pct)
        ceiling = cm24 / target_r
        cm12_est = cm24 * 0.60
        c12_ceil = cm12_est / 1.2

        status = "🟢 Healthy" if ceiling > 40 else ("🟡 Moderate" if ceiling > 28 else "🔴 Tight")
        st.markdown(f"### 24-month CAC ceiling: **${ceiling:.2f}**")
        st.markdown(f"12-month ceiling: **${c12_ceil:.2f}** &nbsp;|&nbsp; Status: {status}")
        st.markdown(f"Implied 24-mo CM/customer: **${cm24:.2f}**")

    with col_b:
        sens_data = pd.DataFrame([
            {"Target ratio": r, "24-mo ceiling": round(cm24 / r, 2), "12-mo ceiling": round(cm12_est / 1.2, 2),
             "Posture": "aggressive" if r < 1.4 else ("balanced" if r < 1.8 else "conservative")}
            for r in [1.2, 1.4, 1.6, 1.8, 2.0, 2.2]
        ])
        st.markdown("**Ceiling sensitivity table**")
        st.dataframe(sens_data, use_container_width=True, hide_index=True)

    st.subheader("Meta — marginal efficiency curve")
    spend_range = np.arange(100_000, 1_200_001, 50_000)
    ref_spend, base_cac, alpha = 640_000, 31.2, 0.28
    cac_curve = base_cac * (spend_range / ref_spend) ** alpha

    fig2 = go.Figure()
    fig2.add_scatter(x=spend_range / 1000, y=cac_curve,
                     mode="lines", name="CAC", line=dict(color="#2196F3", width=2.5))
    fig2.add_hline(y=ceiling, line_dash="dash", line_color="#F44336",
                   annotation_text=f"24-mo CAC ceiling ${ceiling:.0f}")
    fig2.update_layout(height=320, xaxis_title="Monthly spend ($K)", yaxis_title="Implied CAC ($)")
    st.plotly_chart(fig2, use_container_width=True)

# ─────────────────────────────────────────────────────────────────────────────
# TAB 3: SURVIVAL CURVES
# ─────────────────────────────────────────────────────────────────────────────
with tab3:

    col1, col2, col3, col4 = st.columns(4)
    latest = survival_df.dropna(subset=["survival_m06"]).tail(6)
    col1.metric("Avg M3 survival",  f"{latest['survival_m03'].mean()*100:.1f}%")
    col2.metric("Avg M6 survival",  f"{latest['survival_m06'].mean()*100:.1f}%")
    col3.metric("Avg M12 survival", f"{latest['survival_m12'].dropna().mean()*100:.1f}%")
    col4.metric("Avg M24 survival", f"{latest['survival_m24'].dropna().mean()*100:.1f}%")

    st.subheader("Survival curves by acquisition cohort year")
    fig3 = go.Figure()
    mob_cols = {1: "survival_m01", 3: "survival_m03", 6: "survival_m06",
                9: "survival_m09", 12: "survival_m12", 18: "survival_m18", 24: "survival_m24"}
    colors = {2022: "#1565C0", 2023: "#2E7D32", 2024: "#BF360C"}

    for year in [2022, 2023, 2024]:
        grp = yoy_df[yoy_df["cohort_year"] == year].iloc[0]
        xs, ys = [0], [1.0]
        for mob, col in mob_cols.items():
            val = grp.get(col)
            if pd.notna(val):
                xs.append(mob)
                ys.append(val)
        dash = "dot" if year == 2024 else "solid"
        fig3.add_scatter(x=xs, y=ys, mode="lines+markers", name=str(year),
                         line=dict(color=colors[year], width=2.5, dash=dash),
                         marker=dict(size=5))

    fig3.update_layout(height=360, xaxis_title="Month on book",
                       yaxis_title="Survival rate", yaxis_tickformat=".0%",
                       legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig3, use_container_width=True)

    st.subheader("Churn cliff detection")
    cliffs = hazard_df[hazard_df["is_cliff"]]
    if len(cliffs):
        st.warning(f"High-churn months detected: {', '.join('M' + str(m) for m in cliffs['mob'].tolist())}. Investigate onboarding and billing cadence at these points.")
    else:
        st.success("No major churn cliffs detected.")
    fig4 = px.bar(hazard_df, x="mob", y="avg_hazard",
                  color="is_cliff", color_discrete_map={True: "#F44336", False: "#90CAF9"},
                  labels={"avg_hazard": "Avg monthly hazard", "mob": "Month on book"}, height=260)
    fig4.update_layout(showlegend=False)
    st.plotly_chart(fig4, use_container_width=True)

# ─────────────────────────────────────────────────────────────────────────────
# TAB 4: CHANNEL ECONOMICS
# ─────────────────────────────────────────────────────────────────────────────
with tab4:

    st.subheader("Channel contribution margin & guardrail assessment")
    sort_by = st.selectbox("Sort by", ["cm24_cac_ratio", "avg_cac", "avg_cm24", "customers"], index=0)
    ch = channel_df.sort_values(sort_by, ascending=(sort_by == "avg_cac"))

    fig5 = go.Figure()
    fig5.add_bar(x=ch["channel"], y=ch["avg_cac"], name="Actual CAC", marker_color="#2196F3")
    fig5.add_bar(x=ch["channel"], y=ch["avg_cm24"] / 1.6, name="24-mo ceiling (1.6× target)",
                 marker_color="rgba(76,175,80,0.3)", marker_line=dict(color="#4CAF50", width=1.5))
    fig5.update_layout(barmode="overlay", height=320, yaxis_title="$ per customer",
                       legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig5, use_container_width=True)

    def flag_row(row):
        if row["recommendation"] == "scale":
            return ["background-color: #e8f5e9"] * len(row)
        if row["recommendation"] == "hold":
            return ["background-color: #fff8e1"] * len(row)
        return ["background-color: #ffebee"] * len(row)

    st.dataframe(
        ch.style.apply(flag_row, axis=1)
               .format({"avg_cac": "${:.1f}", "avg_cm24": "${:.1f}", "cm24_cac_ratio": "{:.2f}×"}),
        use_container_width=True, hide_index=True
    )

# ─────────────────────────────────────────────────────────────────────────────
# TAB 5: PAYBACK SIMULATOR
# ─────────────────────────────────────────────────────────────────────────────
with tab5:

    st.subheader("Retention-adjusted payback simulator")
    st.caption("Models cumulative contribution margin vs CAC using observed survival curves — not simple LTV math.")

    col_a, col_b = st.columns([1, 1.6])
    with col_a:
        sim_cac   = st.slider("CAC ($)",              10, 80, 34, 1)
        sim_arpu  = st.slider("Monthly ARPU ($)",      8, 30, 14, 1)
        sim_gm = st.slider("Gross margin %", 30, 70, 52, 1, key="gm_slider_2") / 100
        sim_churn = st.slider("Monthly churn rate %",  3, 20,  8, 1) / 100
        sim_vc = st.slider("Variable cost %", 5, 20, 12, 1, key="vc_slider_sim") / 100

        net_rate   = sim_gm - sim_vc
        retained   = 1.0
        cum_cm     = 0.0
        payback_mo = None
        months, cms, cacline = [], [], []
        for m in range(1, 25):
            retained *= (1 - sim_churn)
            cum_cm   += retained * sim_arpu * net_rate
            months.append(m)
            cms.append(round(cum_cm, 2))
            cacline.append(sim_cac)
            if payback_mo is None and cum_cm >= sim_cac:
                payback_mo = m

        cm24_val = cms[-1]
        ratio    = cm24_val / sim_cac
        pb_str   = f"Month {payback_mo}" if payback_mo else "> 24 months"
        status_c = "success" if payback_mo and payback_mo <= 12 else ("warning" if payback_mo else "error")
        st.info(f"**Payback: {pb_str}** · 24-mo CM: ${cm24_val:.2f} · CM/CAC: {ratio:.2f}×")

    with col_b:
        fig6 = go.Figure()
        fig6.add_scatter(x=months, y=cms, name="Cumulative CM", fill="tozeroy",
                         line=dict(color="#4CAF50", width=2.5))
        fig6.add_scatter(x=months, y=cacline, name="CAC", mode="lines",
                         line=dict(color="#F44336", dash="dash", width=1.5))
        if payback_mo:
            fig6.add_vline(x=payback_mo, line_dash="dot", line_color="#FF9800",
                           annotation_text=f"Payback M{payback_mo}")
        fig6.update_layout(height=320, xaxis_title="Month on book",
                           yaxis_title="Cumulative $ per customer",
                           legend=dict(orientation="h", y=1.1))
        st.plotly_chart(fig6, use_container_width=True)

    st.subheader("CAC sensitivity: payback at different spend levels")
    rows = []
    for test_cac in range(15, 65, 5):
        ret, cm, pb = 1.0, 0.0, None
        for m in range(1, 25):
            ret *= (1 - sim_churn)
            cm  += ret * sim_arpu * net_rate
            if pb is None and cm >= test_cac:
                pb = m
        rows.append({"CAC": f"${test_cac}", "Payback month": pb if pb else ">24",
                     "24-mo CM": f"${cm:.2f}", "CM/CAC": f"{cm/test_cac:.2f}×",
                     "Guardrail": "✓" if cm / test_cac >= 1.6 else "✗"})
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
