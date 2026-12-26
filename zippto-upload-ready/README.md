# Zippto Night Owl: Late-Night Profitability Analysis

Analysis of Zippto's midnight-to-4 AM IST delivery launch (`zippto_night_owl_v1.1.zip`): data quality audit, unit economics, 12 business questions in DuckDB SQL, A/B experiment readout, 4-week demand forecast, CFO memo, and interactive Streamlit dashboard.

## Key Finding

**Night orders lose ₹21.52/order (−₹6.32L over 8 weeks)** — while Day orders earn **+₹97.17/order (+₹1.40Cr)**. However, **84% of losses** come from Hyderabad (−₹52.14/order) and Gurugram (−₹50.65/order) due to fixed night store cost dilution (₹2,300/store/night). Free night delivery cut variable CM/user by **−31.0% (p = 5.5e-48)** while its order lift decayed from **+36.6% (W9) to 0.0% (W16)**.

**Recommendation:** End free night delivery (restore ₹25 fee) and consolidate Hyderabad & Gurugram from 4 to 2 night-enabled stores each.

## Repository Structure

```
zippto-night-owl/
├── app.py                        # Interactive Streamlit dashboard (+ Ask the Data chat)
├── sql/
│   └── answer_table.sql          # DuckDB SQL for all 12 business questions
├── src/
│   ├── 01_eda_audit.py           # Initial raw data audit
│   ├── 02_clean_and_verify.py    # Canonical cleaning pipeline -> data/clean/zippto.duckdb
│   └── 03_analysis_and_12q.py    # 12 Qs, unit economics, A/B readout, bonus analyses
├── outputs/                      # Generated CSV/JSON result tables
└── report/
    ├── CFO_MEMO.md               # 1-page executive CFO memo (M6)
    └── FULL_REPORT.md            # Complete submission report (M1–M7 + Bonus)
```

## Quickstart

```bash
# 1. Place zippto_night_owl_v1.1.zip contents into data/raw/
# 2. Run cleaning & analysis
python src/02_clean_and_verify.py
python src/03_analysis_and_12q.py
# 3. Launch dashboard
streamlit run app.py
```
