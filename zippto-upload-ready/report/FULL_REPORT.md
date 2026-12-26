# Zippto Night Owl: Full Analysis Report

**Dataset:** `zippto_night_owl_v1.1.zip` (340,249 raw order rows · 16 weeks: 3 Aug – 22 Nov 2026 · Night launch: Week 9, 28 Sep 2026 00:00 IST)  
**Tools:** Python 3.12, DuckDB, Pandas, SciPy, Plotly, Streamlit

---

## M1. Data Quality Audit & Cleaning Pipeline

Every planted data quality issue was audited, quantified, and fixed in `src/02_clean_and_verify.py` before building `data/clean/zippto.duckdb`:

| Issue | Raw Rows Affected | Detection & Fix | Impact if Missed |
| :--- | ---: | :--- | :--- |
| **Mixed UTC & IST timestamps** (`source_system = 'legacy_pos'`) | **102,224** | All `legacy_pos` rows end in `'Z'` (UTC). Converted to `Asia/Kolkata` (+05:30). | **17,710 rows** flip between Night (00–04) and Day across midnight! |
| **Non-canonical city spellings & whitespace** | **102,359** | Mapped `blr`, `bangalore`, `bengaluru ` → `Bengaluru`; `bombay`, `mumbai ` → `Mumbai`; `gurgaon`, `gurugram ` → `Gurugram`; `hyd`, `hyderabad ` → `Hyderabad`. **0** unmapped, **0** mismatches vs `stores.csv`. | Splits cities into 13 fake values in `GROUP BY` and breaks store joins. |
| **Cross-system & exact duplicate rows** | **3,702** | Naive `drop_duplicates()` catches only **1,133** exact duplicates. Deduplicating on `(order_id, status)` *after* normalizing city + IST catches all **3,702** (3,477 DELIVERED, 123 REFUNDED, 102 CANCELLED). | Inflates order counts, GMV, and revenue by **2,569 missed duplicates**. |
| **Test orders** (`is_test = True`, `customer_id = 'C_TEST_QA'`, `gmv = ₹1`) | **900** (917 raw) | Filtered out after deduplication (`886` DELIVERED + `31` CANCELLED raw). Verified **0** non-test rows have `\|gmv\| ≤ 5.0`. | Skews AOV, conversion, and order counts. |
| **Refund rows linked by `-R` suffix** (`status = 'REFUNDED'`, negative `gmv`) | **10,005** | Separate negative rows whose `order_id` carries a `-R` suffix (`O0000008-R` → `O0000008`). Stripped `-R` and aggregated onto `DELIVERED`: **10,005 / 10,005 (100%)** linked, **0** orphans, **0** over-refunds. | Net GMV and Refund Rate silently compute as **₹0 / 0.00%** on an exact `order_id` join! |
| **Cancelled orders** (`status = 'CANCELLED'`) | **8,661** | Excluded from delivered-order KPIs per `questions.md` definitions. | Inflates delivered order counts and revenue. |

**Row-count reconciliation:**
`340,249` raw → `−3,702` duplicates → `336,547` → `−900` test orders → `335,647` → `−8,661` cancelled → `−10,005` refund rows (joined as `refund_gmv` column) → **`316,981` cleaned delivered orders** (`173,726` since launch: `29,343` Night + `144,383` Day).

---

## M2. Unit Economics (Since Launch: Weeks 9–16)

Formula from `cost_sheet.json` and `cost_rider_by_hour.csv`:
- **Net Revenue** = `0.22 × (GMV − Discount) + Delivery Fee`
- **Packaging Cost** = `₹7.00 / order`
- **Rider Cost** = `₹58` (00–03 IST), `₹42` (04–05 & 22–23 IST), `₹34` (06–21 IST)
- **Night Store Cost** = `₹2,300 × 16 night-enabled stores × 56 nights` = **`₹2,060,800`** (896 store-nights; 0 zero-order store-nights)

### By Hour Band (Since Launch)

| Hour Band (IST) | Orders | AOV (₹) | Avg Disc (₹) | Avg Fee (₹) | Net Rev / Ord (₹) | Rider (₹) | Pack (₹) | Store Cost / Ord (₹) | CM / Ord (₹) | CM incl. 22% Refund GM (₹) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **00–04 (Night)** | 29,343 | 475.08 | 10.84 | 11.58 | 113.71 | 58.00 | 7.00 | 70.23 | **−21.52** | −24.36 |
| **06–22 (Day)** | 129,727 | 575.28 | 11.73 | 15.00 | 138.98 | 34.00 | 7.00 | 0.00 | **+97.98** | +95.70 |
| **22–24 (Late Eve)** | 14,656 | 575.48 | 11.74 | 15.00 | 139.02 | 42.00 | 7.00 | 0.00 | **+90.02** | +87.68 |

### Night Unit Economics & Breakeven by City

| City | Night Orders | Var. CM before Store Cost (₹/ord) | Store Cost (₹/ord) | **CM / Night Order (₹)** | Total Night CM (₹) | Orders / Store-Night | Breakeven (Current) | Breakeven (₹25 Fee) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Hyderabad** | 5,061 | +49.65 | 101.80 | **−52.14** | −263,896 | 22.6 | 46.3 | ~37.1 |
| **Gurugram** | 5,239 | +47.68 | 98.34 | **−50.65** | −265,380 | 23.4 | 48.2 | ~37.1 |
| **Mumbai** | 8,973 | +48.01 | 57.42 | **−9.41** | −84,422 | 40.1 | 47.9 | ~37.1 |
| **Bengaluru** | 10,070 | +49.39 | 51.16 | **−1.77** | −17,816 | 45.0 | 46.6 | ~37.1 |

**Conclusion:** Night orders are currently **margin-negative** (−₹21.52/order, −₹631,513 total), driven by fixed night store cost dilution in Hyderabad/Gurugram and the ₹25 free-delivery subsidy.

---

## M3. The 12 Business Questions (Answer Table)

Full reproducible DuckDB SQL for every question is in [`sql/answer_table.sql`](../sql/answer_table.sql) and `outputs/answers_12q.json`.

| # | Question | Answer |
| :--- | :--- | :--- |
| **1** | Delivered orders after cleaning (all 16 weeks) | **316,981** |
| **2** | Net GMV (GMV − refunds) by city since launch, ranked | **1. Bengaluru:** ₹32,123,771.74 · **2. Mumbai:** ₹29,164,027.49 · **3. Gurugram:** ₹17,017,372.66 · **4. Hyderabad:** ₹16,815,852.52 |
| **3** | Share of orders since launch that are night orders (%) | **16.89%** (29,343 / 173,726) |
| **4** | Average order value (GMV), night vs day since launch | **Night:** ₹475.08 · **Day:** ₹575.30 |
| **5** | On-time % (delivered ≤ promised minutes), night vs day | **Night:** 80.31% (12.51 / 15.0 min) · **Day:** 66.58% (9.12 / 10.0 min) |
| **6** | Contribution margin per order, night vs day since launch | **Night:** −₹21.52 (−₹631,513.43 total) · **Day:** +₹97.17 (+₹14,030,313.76 total) |
| **7** | City with most negative CM per night order | **Hyderabad** (−₹52.14 / night order) |
| **8** | Night repeat rate (2+ night orders among night buyers) | **85.72%** (7,687 / 8,968 customers) |
| **9** | Refund rate (refunded GMV % of GMV), night vs day | **Night:** 2.72% · **Day:** 1.81% |
| **10** | Duplicate order rows removed | **3,702** (3,477 DELIVERED, 123 REFUNDED, 102 CANCELLED) |
| **11** | Raw rows with timestamps stamped in UTC | **102,224** (`source_system = 'legacy_pos'`, ending in `'Z'`) |
| **12** | Experiment night orders/user (free_delivery vs control) & % lift | **free_delivery:** 0.7467 (15,754 / 21,098) · **control:** 0.6501 (13,589 / 20,902) · **Lift: +14.85%** |

---

## M4. Experiment Readout (`free_delivery` vs `control`)

- **Randomization & SRM Check:** 21,098 treatment vs 20,902 control (χ² = 0.915, **p = 0.339** — clean 50/50 split). City balance **p = 0.44+**.
- **Pre-Launch Balance (Weeks 1–8):** Orders/user `3.4076` vs `3.4141` (**p = 0.826**); GMV/user **p = 0.534**; AOV **p = 0.138**.

### Post-Launch Outcomes (ITT & Order-Level)

| Metric | Free Delivery | Control | Abs Diff | 95% CI | % Lift | p-value |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: |
| Night conversion rate | 21.53% | 21.18% | +0.35 pp | [−0.43, +1.14 pp] | +1.67% | 0.377 |
| **Night orders / assigned user** | **0.7467** | **0.6501** | **+0.0966** | **[+0.0670, +0.1262]** | **+14.85%** | **1.66e-10** |
| Night orders / night buyer | 3.4685 | 3.0703 | +0.3982 | [+0.3291, +0.4674] | +12.97% | 2.17e-29 |
| Night repeat rate (buyers) | 88.11% | 83.26% | +4.85 pp | [+3.41, +6.30 pp] | +5.83% | 5.34e-11 |
| Night AOV (GMV) | ₹475.54 | ₹474.54 | +₹0.99 | [−₹4.19, +₹6.18] | +0.21% | 0.707 |
| Var. CM / night order (excl. store) | ₹37.26 | ₹61.99 | **−₹24.73** | [−₹25.86, −₹23.59] | **−39.89%** | < 1e-300 |
| **Var. CM / user (excl. store)** | **₹27.82** | **₹40.30** | **−₹12.48** | **[−₹14.16, −₹10.80]** | **−30.96%** | **5.50e-48** |

### Novelty Effect (Weekly Decay)

Weekly % lift in night orders/user decays linearly at **−4.26 pp/week** (R² = **0.814**, **p = 0.0022**):
`W9: +36.6%` → `W10: +27.2%` → `W11: +12.1%` → `W12: +14.4%` → `W13: +10.2%` → `W14: +12.5%` → `W15: +7.5% (p=0.062)` → **`W16: −0.03% (p=0.994)`**.

**Could the experiment result be wrong?** Yes — two risks deserve honesty: (1) an 8-week window captures initial novelty decay, not whether a small subset of heavy users retains habit post-removal; (2) we measured **assigned-user** spillover within the same stores, so mild rider-capacity interference (SUTVA) between groups at peak midnight hours cannot be ruled out.

---

## M5. Interactive Dashboard

Run locally with:
```bash
.venv\Scripts\streamlit.exe run app.py
```
Includes sidebar filters (**City**, **Hour Band**, **Week Range**, **Experiment Group**, **Since Launch**), KPI cards, CM waterfall, breakeven chart, store-level drill-down, experiment novelty decay plot, complete 12-question SQL table, 4-week forecast, and **Ask the Data** live DuckDB chat.

---

## M7. AI Judgment

- **Where AI helped:** Rapidly scaffolding the DuckDB SQL answer table, automating statistical validation (SRM, Welch t-tests, novelty regression, DiD), and building the multi-tab Streamlit + Plotly dashboard in minutes.
- **How we checked it:** Every metric was cross-verified independently in Pandas (`src/02_clean_and_verify.py`) and DuckDB SQL (`src/03_analysis_and_12q.py`), with row-count reconciliation checks, referential integrity checks, and store-night calendar checks.
- **Where the first pass was wrong (caught by verification!):**
  1. **Silent 0% refund join:** Our first cleaning script joined `REFUNDED` rows on exact `order_id`, returning **10,005 orphan rows (0% matched)**. Inspecting the IDs revealed every refund carries a `-R` suffix (`O0000008-R`). Fixing the join attached all ₹3.37M of refunds cleanly.
  2. **DuckDB ISO-8601 `'Z'` auto-parsing:** In Q11 SQL, `CAST(created_at AS VARCHAR) LIKE '%Z'` returned `0` because DuckDB auto-parsed `created_at` into a `TIMESTAMP` on CSV load, dropping the `'Z'`. Cross-checking `source_system = 'legacy_pos'` and raw Pandas strings confirmed all **102,224** rows end in `'Z'`.

---

## Bonus Analyses

- **Do night users order more during the day?** No causal halo (`+0.0326` orders/user, +0.95%, p = 0.275; DiD `+0.0392`, p = 0.125). Observational DiD: night buyers `−0.015` vs non-night buyers `+0.038`.
- **4-week night demand forecast (Weeks 17–20):** Linear trend `−51.6` orders/week (R² = 0.705, p = 0.0091):
  - **W17:** 3,436 (95% PI: 3,162–3,710)
  - **W18:** 3,384 (95% PI: 3,091–3,678)
  - **W19:** 3,332 (95% PI: 3,017–3,648)
  - **W20:** 3,281 (95% PI: 2,942–3,620)
- **Ask the Data chat:** Built into Tab 6 of `app.py` (intent-routed live DuckDB SQL, zero API keys required).
