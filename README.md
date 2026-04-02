# DTC Growth Analytics — Cohort \& CAC Intelligence System

A production-grade analytics framework built to answer the questions that drive profitable subscription growth:

* **Where should we scale, hold, or cut acquisition spend — and why?**
* **What is our true CAC ceiling, based on contribution margin, not revenue LTV?**
* **Which cohorts are tracking toward profitable 24-month economics?**
* **When does the business actually recover its acquisition investment?**

This project simulates the measurement infrastructure I'd build on day one at a high-growth DTC subscription brand. It's designed around real operational constraints: imperfect attribution, Finance alignment on margin inputs, and the need to make decisions before 24-month cohort data matures.

\---

## What this models

### Cohort contribution margin (12 \& 24 months)

Tracks CM per customer — not revenue — at 12 and 24 months post-acquisition. Revenue LTV overstates unit economics by ignoring COGS, variable costs, and refunds. Every guardrail in this system is anchored to contribution margin.

### CAC guardrails

Defines CAC ceilings as `expected\_CM / target\_CM\_CAC\_ratio` at each horizon. This framework:

* Ties acquisition efficiency directly to downstream profitability
* Provides channel-level headroom analysis (not just a single blended ceiling)
* Models diminishing returns to identify spend saturation before it becomes a problem

### Survival curves \& retention diagnostics

Computes month-by-month survival rates (% of original cohort still active) rather than rolling retention rates, which mask compounding churn. Includes:

* Churn cliff detection at key MOB inflection points
* Year-over-year milestone comparison (M1, M3, M6, M12, M24)
* Early quality flags using M6 survival as a leading indicator

### Channel economics

Links channel spend to CAC, retention quality, and 24-month CM in a single decision table. Monthly refresh surfaces which channels to scale, hold, or cut — with the reasoning made explicit.

### Retention-adjusted payback simulator

Goes beyond `CAC / (ARPU × GM%)`. Discounts monthly CM contributions by the actual probability a customer is still alive at each month — giving an honest view of when the business recovers its acquisition spend.

\---

## Project structure

```
freebird-growth-analytics/
├── data/
│   └── generate\_cohorts.py       # Synthetic data: customers, orders, ad spend
├── models/
│   ├── cohort\_cm\_model.py        # 12/24-mo CM by cohort and channel
│   ├── cac\_guardrails.py         # CAC ceilings, sensitivity, marginal efficiency
│   ├── survival\_curves.py        # Survival rates, churn cliffs, YoY comparison
│   └── payback\_simulator.py      # Retention-adjusted payback scenarios
├── sql/
│   ├── cohort\_acquisition.sql    # Core cohort build (source of truth table)
│   ├── retention\_milestones.sql  # Survival at M1/3/6/12/24 with eligibility filter
│   └── channel\_cm\_summary.sql    # Monthly channel economics decision table
├── dashboard/
│   └── app.py                    # Interactive Streamlit dashboard
├── outputs/                      # Generated CSVs (created on first run)
└── requirements.txt
```

\---

## Quickstart

```bash
git clone https://github.com/YOUR\_USERNAME/freebird-growth-analytics.git
cd freebird-growth-analytics
pip install -r requirements.txt

# 1. Generate synthetic data (\~180K customers, \~1.1M orders)
python data/generate\_cohorts.py

# 2. Run models in order
python models/cohort\_cm\_model.py
python models/survival\_curves.py
python models/cac\_guardrails.py
python models/payback\_simulator.py

# 3. Launch interactive dashboard
streamlit run dashboard/app.py
```

\---

## Key design decisions

**Why contribution margin, not LTV?**
Revenue LTV is a top-line metric. A $120 LTV customer at 35% gross margin is worth $42 in contribution — very different from the same LTV at 55% GM ($66). CAC ceilings and payback calculations must use the dollars that actually flow to the business.

**Why survival curves, not retention rate?**
Month-over-month retention rate (active this month / active last month) compounds in ways that make cross-cohort comparison misleading. Survival rate — % of original cohort still active at month N — gives an unambiguous picture of cohort quality across any horizon.

**Why retention-adjusted payback?**
Simple payback (`CAC / monthly\_CM`) assumes every customer stays subscribed indefinitely. Retention-adjusted payback discounts each month's CM contribution by the empirical probability a customer is still alive, giving a more accurate picture of when CAC is actually recovered.

**Why a 1.6× CM/CAC guardrail at 24 months?**
This leaves margin to absorb uncertainty in attribution, early-cohort extrapolation, and macro churn shifts. A 1.0× ratio means you break even — no room for error. The sensitivity table in `cac\_guardrails.py` makes the tradeoff between risk posture and spend capacity explicit.

\---

## What I'd do with real data

* Replace synthetic survival curves with observed Kaplan-Meier estimates from the actual subscription system
* Pull CAC from ad platform APIs (Meta, Google) rather than spend/customer ratios — impression-level data improves channel precision
* Integrate Finance inputs: actual COGS, refund rates, and contribution margin definitions should be owned jointly, not estimated
* Add creative and offer dimensions to the channel table — which ad creative or trial structure predicts the best-quality cohorts?
* Build an alerting layer: flag cohorts where M3 survival deviates more than 2pp from forecast, triggering an investigation before 12-month economics are locked in

\---

## Built by

**Satyra Miles** — Growth Analytics Lead  
10+ years in DTC and subscription analytics (Hims \& Hers, Dollar Shave Club, Glossier, Noom)  
[satyra.ca@gmail.com](mailto:satyra.ca@gmail.com)

## Dashboard Previews

![Cohort CM](screenshots/Screenshot%202026-04-01%20154421.png)

![CAC Guardrails](screenshots/Screenshot%202026-04-01%20154428.png)

![Survival Curves](screenshots/Screenshot%202026-04-01%20154440.png)

![Channel Economics](screenshots/Screenshot%202026-04-01%20154448.png)

![Payback Simulator](screenshots/Screenshot%202026-04-01%20154500.png)
