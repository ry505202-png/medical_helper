# MediSync Requirements Traceability Matrix

All datasets, forecasts, proposals, and explanations in MediSync use **simulated data only**. Every stock redistribution proposal requires **explicit human approval** and is never auto-executed.

---

## 1. Core Features Traceability

| Core Feature | Backend Service & Models | API Endpoint(s) | Frontend UI Screen & Components | Automated Tests |
| --- | --- | --- | --- | --- |
| **1. Predictive Stockout** | `backend/app/services/forecast.py` (`get_stockout_risks`, `compute_backtest_mape`), `ConsumptionHistory`, `InventoryBatch` | `GET /api/v1/stockout-risks` (`backend/app/api/v1/forecasts.py`) | **Stockout Risks** (`frontend/src/pages/StockoutPage.tsx`), `ForecastChart.tsx` (P10/P90 confidence band + data-table toggle) | `backend/tests/test_forecast.py`, `frontend/src/pages/Pages.test.tsx`, `frontend/e2e/workflow.spec.ts` |
| **2. Expiry Intelligence** | `backend/app/services/expiry.py` (`get_expiry_risks` FEFO logic), `InventoryBatch` | `GET /api/v1/expiry-risks` (`backend/app/api/v1/expiry.py`) | **Expiry** (`frontend/src/pages/ExpiryPage.tsx`) | `backend/tests/test_expiry.py`, `frontend/src/pages/Pages.test.tsx` |
| **3. Smart Redistribution** | `backend/app/services/redistribution.py` (`solve_redistribution_matching`, `review_transfer_proposal`), `TransferProposal`, `TransferAuditLog` | `GET /api/v1/transfer-proposals`, `POST /api/v1/transfer-proposals/generate`, `POST /api/v1/transfer-proposals/{id}/approve`, `POST /api/v1/transfer-proposals/{id}/reject`, `GET /api/v1/audit-logs` (`backend/app/api/v1/transfers.py`) | **Redistribution** (`frontend/src/pages/RedistributionPage.tsx`), `ConfirmReviewModal.tsx` (focus-trapped human approval dialog + audit log table) | `backend/tests/test_redistribution.py`, `backend/tests/test_integration_and_coverage.py` (Hypothesis property tests + RBAC), `frontend/src/pages/Pages.test.tsx`, `frontend/e2e/workflow.spec.ts` |
| **4. Procurement Planning** | `backend/app/services/procurement.py` (`get_procurement_recommendations`), `ProcurementRecommendation` | `GET /api/v1/procurement-recommendations` (`backend/app/api/v1/procurement.py`) | **Procurement** (`frontend/src/pages/ProcurementPage.tsx`) | `backend/tests/test_procurement.py`, `frontend/src/pages/Pages.test.tsx` |
| **5. AI Decision Intelligence** | `backend/app/services/explain.py` (`explain_risk`, `answer_assistant_question`, numeric grounding & prompt-injection guardrails) | `GET /api/v1/explanations/{risk_id}`, `POST /api/v1/assistant` (`backend/app/api/v1/advisor.py`) | **Overview** (`OverviewPage.tsx`), `InlineExplanationPanel.tsx`, **AI Assistant** (`AssistantPage.tsx`) | `backend/tests/test_explain.py`, `frontend/src/components/Components.test.tsx`, `frontend/src/pages/Pages.test.tsx`, `frontend/e2e/workflow.spec.ts` |

---

## 2. Real-World Problem Traceability

| Real-World Problem | How MediSync Solves It | Code & Endpoint | UI Screen | Verification Tests |
| --- | --- | --- | --- | --- |
| **Unexpected shortages** | Holt-Winters exponential smoothing (with moving-average fallback for short history) predicts `days_until_stockout`, `stockout_date`, P10/P90 bounds, and `CRITICAL` (<7d) / `HIGH` (<14d) tiers. | `backend/app/services/forecast.py` -> `GET /api/v1/stockout-risks` | **Overview** KPIs & **Stockout Risks** (`StockoutPage.tsx`, `ForecastChart.tsx`) | `test_golden_scenario_facility_a_medicine_x_stockout_about_4_days`, `test_zero_consumption_zero_stock_and_expired_stock_edge_cases` |
| **Poor cross-facility visibility** | Aggregates all active facilities × essential medicines into a unified risk heatmap, top-actions list, and natural-language grounded Q&A. | `backend/app/services/forecast.py`, `backend/app/services/explain.py` -> `GET /api/v1/stockout-risks`, `POST /api/v1/assistant` | **Overview** (`OverviewPage.tsx` Facility × Medicine Risk Heatmap) & **AI Assistant** (`AssistantPage.tsx`) | `test_full_supply_chain_api_integration_and_audit_trail`, `Pages.test.tsx`, `e2e/a11y.spec.ts` |
| **Expiry from poor demand planning** | FEFO batch projection compares remaining shelf life against forecasted demand to flag `EXPIRED`, `AT_RISK`, and `EXPIRING_30D` batches and quantify expected wastage units/value. | `backend/app/services/expiry.py` -> `GET /api/v1/expiry-risks` | **Expiry** (`ExpiryPage.tsx`) | `test_fefo_ordering_consumes_earliest_batch_first`, `test_golden_scenario_facility_b_medicine_x_flagged_at_risk` |
| **Delayed procurement** | Computes `reorder_point = lead_time_demand + safety_stock` (at 95% service level), deducts active inbound transfers to prevent double-counting, and surfaces `suggested_order_date` + urgency. | `backend/app/services/procurement.py` -> `GET /api/v1/procurement-recommendations` | **Procurement** (`ProcurementPage.tsx`) | `test_lead_time_edge_cases_and_zero_demand`, `test_double_counting_prevention_across_redistribution_and_open_orders` |
| **Inefficient distribution** | Matches donor surplus (retaining safety stock + shelf-life >= transit + buffer) to shortage facilities, prioritizes near-expiry batches, and enforces human-in-the-loop approval with immutable audit logging. | `backend/app/services/redistribution.py` -> `GET /api/v1/transfer-proposals`, `POST /api/v1/transfer-proposals/{id}/approve`, `GET /api/v1/audit-logs` | **Redistribution** (`RedistributionPage.tsx`, `ConfirmReviewModal.tsx`) & **Demo Scenario** walkthrough | `test_property_constraints_never_violated`, `test_golden_scenario_b_to_a_medicine_x_and_never_auto_executes`, `e2e/workflow.spec.ts` |

## Demo Mode & Human-in-the-Loop Authorization

- **Demo Mode (`MEDISYNC_DEMO_MODE=true`)**: Exists strictly for simulated data evaluation; auto-starts as `approver` in the UI with a header role switcher (`viewer`, `pharmacist`, `approver`) backed by `POST /api/v1/auth/demo-session`.
- **Production Auth**: `MEDISYNC_DEMO_MODE=false` is enforced in production, requiring real credentials at `POST /api/v1/auth/login`.
- **Authorised Personnel Guardrail**: Even in demo mode, `viewer` is blocked (`403`) from approving/rejecting transfers, and every `approver` decision is recorded in `transfer_audit_logs`.
