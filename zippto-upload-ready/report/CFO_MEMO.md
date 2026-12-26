# Executive Memo: Zippto Night Owl Decision

**To:** CFO, Zippto  
**From:** Data Analytics  
**Date:** 26 December 2026  
**Subject:** Night Owl (00:00–04:00 IST) — Keep, Reprice, and Consolidate (Do Not Shut Down Everywhere)

---

## Decision

**1. End free night delivery immediately** (restore the standard ₹25 night delivery fee for all users).  
**2. Consolidate night-enabled stores in Hyderabad and Gurugram** from 4 stores to 2 stores per city.  
**3. Keep all 4 night-enabled stores open in Bengaluru and Mumbai** under the restored ₹25 fee.

Night Owl **is currently losing money** (−₹21.52/order, **−₹6.32 lakh** over 8 weeks), but **it is not structurally broken**. Under the ₹25 delivery fee and right-sized store footprint, the business flips from cash-burning to **margin-positive** without sacrificing our core Bengaluru and Mumbai demand.

---

## Three Pieces of Evidence

### 1. Losses are driven by fixed store-cost dilution and city mix — not variable unit costs
- Before fixed store costs (₹2,300/store/night), night orders earn **+₹48.71/order** variable contribution margin (in every city: ₹47.68–₹49.65).
- Fixed store cost dilution creates a massive gap across cities:
  - **Hyderabad:** 22.6 orders/store-night → store cost **₹101.80/order** → **−₹52.14 CM/order** (−₹2.64L total)
  - **Gurugram:** 23.4 orders/store-night → store cost **₹98.34/order** → **−₹50.65 CM/order** (−₹2.65L total)
  - **Mumbai:** 40.1 orders/store-night → store cost **₹57.42/order** → **−₹9.41 CM/order** (−₹0.84L total)
  - **Bengaluru:** 45.0 orders/store-night → store cost **₹51.16/order** → **−₹1.77 CM/order** (−₹0.18L total)
- **84% of total night losses (−₹5.29L of −₹6.32L)** come from Hyderabad and Gurugram alone.

### 2. Free night delivery destroyed margin while its volume lift completely evaporated
- Across 42,000 randomized users (SRM p = 0.34, balanced pre-launch p = 0.83), free delivery increased 8-week night orders/user by **+14.85%** (0.7467 vs 0.6501, p = 1.7e-10), driven by frequency (+13.0%) rather than new user conversion (+0.35 pp, p = 0.38).
- However, it cut variable contribution margin per order by **−₹24.73** (₹61.99 → ₹37.26) and **per assigned user by −₹12.48 (−31.0%, p = 5.5e-48)**.
- Crucially, the lift was a **novelty effect**: weekly % lift decayed linearly at **−4.26 pp/week** (R² = 0.81, p = 0.0022), from **+36.6% in Week 9** down to **−0.03% in Week 16 (p = 0.994)**.

### 3. Night delivery does not build a statistically significant daytime habit
- Testing Growth's hypothesis causally in the experiment: `free_delivery` vs `control` post-launch day orders/user differed by only **+0.0326 (+0.95%, p = 0.275)**; Difference-in-Differences (Post − Pre) was **+0.0392 (p = 0.125)**.
- In the observational DiD, night buyers' day orders changed by **−0.015** vs **+0.038** for non-night buyers.
- With the ₹25 delivery fee restored, variable CM rises to **~₹62/order**, lowering store breakeven from **~47** to **~37.1 orders/store-night** — making **Bengaluru (45.0)** and **Mumbai (40.1)** immediately profitable, and consolidated **Gurugram/Hyderabad (2 stores each → ~46 orders/store-night)** profitable as well.

---

## Key Risks & Mitigations

| Risk | Likelihood / Impact | Mitigation |
| :--- | :--- | :--- |
| **Longer delivery times after consolidating Hyd/Gur stores** | Medium / Medium | Re-route only overlapping catchment zones; monitor on-time % (currently 80.3% night) weekly and trigger re-expansion if it drops below 72%. |
| **Churn from removing free night delivery** | Medium / Low | Week 16 lift is already 0%, indicating limited incremental sensitivity; phase out with an optional ₹499+ minimum basket free-delivery threshold if needed. |
| **Declining baseline night demand** | Medium / Medium | 4-week forecast shows mild softening (−52 orders/week, ~3,281 by W20); review store-night profitability monthly with a strict floor of 38 orders/store-night. |
| **Higher night refund rate (2.72% vs 1.81% day)** | Low / Medium | Audit top night SKUs and dark-store picking accuracy; including 22% lost gross margin on refunds reduces night CM by an extra **₹2.84/order**. |
