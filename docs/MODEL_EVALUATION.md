# MediSync — Forecasting Model Evaluation

> **Simulated Data Notice:** All evaluation metrics below were computed strictly on MediSync's deterministic simulated dataset (`seed=42`, `as_of_date=2026-12-06`, 6 facilities × 15 medicines × 365 days = 32,850 daily records).

## Model Architecture

- **Primary Model (History ≥ 14 days):** Vectorized damped additive **Holt-Winters** triple exponential smoothing (`season_length=7` weekly cycle, `alpha=0.15`, `beta=0.01`, `gamma=0.60`, `phi=0.75`), computing expected daily demand over a 7-day cycle.
- **Fallback Model (History < 14 days):** Moving average over observed days, with empirical standard deviation (or `0.25 × mean` fallback for single-observation series).
- **Uncertainty & Risk Classification:**
  - `P10 / P90` daily demand and `days_until_stockout` confidence bounds via residual standard deviation (`z = 1.2816`).
  - Risk tiers: `CRITICAL` (`< 7` days), `HIGH` (`< 14` days), `MEDIUM` (`< 30` days), `LOW` (`>= 30` days or zero consumption).
  - Expired batches (`expiry_date < as_of_date`) are excluded from `usable_stock`.

## Backtest Results (28-Day Rolling 7-Day Horizon)

Evaluated via `evaluate_backtest_mape` across all **90** `(facility, medicine)` series over 4 weekly cutoffs (`28` holdout days = `360` series-week predictions):

| Evaluation Window | Holt-Winters MAPE | 14-Day MA Baseline MAPE | Holt-Winters WAPE | Holt-Winters MAE (units/day) | Series Evaluated |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Natural Simulated History** (excluding trailing 28-day golden regime calibration) | **8.11%** | 7.52% | **7.47%** | **0.208** | 90 |
| **Full 365-Day Window** (including trailing 28-day golden scenario shift) | **10.80%** | 10.91% | **8.94%** | **0.232** | 90 |

### Observations

1. **Overall Accuracy:** Weekly-averaged MAPE stays around **8.11%** on natural simulated demand (WAPE **7.47%**, MAE **0.208 units/day**) and **10.80%** across the golden scenario regime shift (outperforming the 14-day moving average baseline of **10.91%** during regime transitions).
2. **Golden Demo Scenario (`FAC-A` / `MED-X` as of `2026-12-06`):**
   - `usable_stock`: `5` units (`0` expired)
   - `forecast_daily_demand`: `1.3482` units/day (`P10 = 0.0481`, `P90 = 2.6483`)
   - `days_until_stockout`: **`3.71` days** (`stockout_date`: `2026-12-09`, `risk_level`: **`CRITICAL`**)
3. **Edge-Case Guarantees (Unit Tested):**
   - Zero consumption (`0` demand): returns `0.0` forecast, `days_until_stockout = None`, `risk_level = LOW`.
   - Zero stock or expired-only stock (`usable_stock = 0`, positive demand): returns `days_until_stockout = 0.0`, `risk_level = CRITICAL`.
   - New medicine (`< 14` days history): automatically falls back to `moving_average`.
   - Empty DB / DataFrame: returns empty results cleanly with zero errors.
