# MediSync — AI Medicine Supply Intelligence Platform

> **Simulated Data Only:** All facilities, medicines, batches, forecasts, and transfer proposals in MediSync are synthetic. Stock redistribution proposals require explicit human approval and are never auto-executed.

---

## Problem

Healthcare networks—especially regional hospitals, clinics, and primary health centers (PHCs)—suffer from recurring medicine supply failures:

- **Unexpected shortages**: Essential medicines run out without early warning when demand spikes or lead times shift.
- **Poor cross-facility visibility**: One facility faces a critical stockout while a nearby depot holds surplus inventory.
- **Expiry from poor demand planning**: Slow-moving batches expire unused due to lack of FEFO (First-Expiry-First-Out) consumption projection.
- **Delayed procurement**: Reorder decisions happen reactively after safety stock is already breached.
- **Inefficient distribution**: Manual, ad-hoc transfers ignore transit times, remaining shelf life, and donor safety buffers.

---

## Solution Overview

**MediSync** is an AI-powered medicine supply intelligence platform built on **FastAPI**, **SQLAlchemy + SQLite**, **Vectorized Pandas/NumPy/Statsmodels**, and **React + TypeScript**. It predicts stockouts, quantifies FEFO expiry wastage, recommends constraint-safe cross-facility redistributions (with mandatory human approval and immutable audit logs), plans residual procurement orders, and provides grounded AI explanations (Gemini with deterministic offline fallback).

---

## Architecture

```mermaid
flowchart LR
  UI["React 19 + TypeScript UI<br/>(Vite, React Query, WCAG 2.2 AA)"] -->|/api/v1/* + Bearer JWT| API["FastAPI Backend<br/>(RBAC, SlowAPI, GZip, Security Headers)"]
  API --> FC["Forecast Engine<br/>(Holt-Winters + MA Fallback)"]
  API --> EX["FEFO Expiry Engine<br/>(Wastage Projection)"]
  API --> RD["Redistribution Solver<br/>(Safety Stock + Shelf-Life Constraints)"]
  API --> PR["Procurement Planner<br/>(ROP + Safety Stock - Inbound Transfers)"]
  API --> AI["Grounded AI Advisor<br/>(Gemini + Offline Template Fallback)"]
  FC & EX & RD & PR & AI --> DB[("SQLite + SQLAlchemy<br/>Indexed Operational & Audit Tables")]
```

---

## Core Features Mapped to the Challenge

| Core Feature | Real-World Problem Solved | Implementation |
| --- | --- | --- |
| **1. Predictive Stockout** | Unexpected shortages | Holt-Winters + moving-average fallback (`GET /api/v1/stockout-risks`), P10/P90 confidence bands, `CRITICAL` (<7d) / `HIGH` (<14d) / `MEDIUM` (<30d) / `LOW` tiers. |
| **2. Expiry Intelligence** | Expiry from poor demand planning | Vectorized FEFO batch consumption projection (`GET /api/v1/expiry-risks`), wastage units/value, and disposal/return/transfer actions. |
| **3. Smart Redistribution** | Poor cross-facility visibility & inefficient distribution | Constraint-safe donor-to-recipient matching (`GET /api/v1/transfer-proposals`), retaining donor safety stock and enforcing shelf-life >= transit + buffer. Human-in-the-loop approval (`POST /api/v1/transfer-proposals/{id}/approve`) with immutable `GET /api/v1/audit-logs`. |
| **4. Procurement Planning** | Delayed procurement | `ROP = lead_time_demand + safety_stock` (95% service level), deducting active inbound transfers (`GET /api/v1/procurement-recommendations`) to prevent double-counting. |
| **5. AI Decision Intelligence** | Poor cross-facility visibility & decision support | Grounded explanations (`GET /api/v1/explanations/{risk_id}`) and Q&A (`POST /api/v1/assistant`) citing only model-derived numbers, with prompt-injection defenses and offline template fallback. |

See [docs/REQUIREMENTS_TRACEABILITY.md](docs/REQUIREMENTS_TRACEABILITY.md) for the complete code, endpoint, UI, and test traceability matrix.

---

## Tech Stack

- **Backend**: Python 3.12+, FastAPI, SQLAlchemy 2.0, SQLite, Pydantic v2, Pandas, NumPy, Statsmodels, PyJWT, Argon2-cffi, SlowAPI.
- **Frontend**: React 19, TypeScript (`strict: true`), Vite 6, React Router 7, TanStack React Query 5.
- **Quality, Security & Accessibility**: Ruff, Black, Mypy (`strict`), Bandit, `pip-audit`, Pytest + Hypothesis, ESLint (`jsx-a11y` strict), Prettier, Vitest + Testing Library, Playwright + `@axe-core/playwright`, Lighthouse CI.

---

## Quick Setup (< 5 Commands)

### Option A: Local Development

```bash
cp .env.example .env
make install
make seed
make dev
```

Windows PowerShell (without `make`):

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.services.seed --seed 42
```

- Frontend: `http://localhost:5173`
- Backend API: `http://localhost:8000`
- Interactive OpenAPI Docs: `http://localhost:8000/docs` (ReDoc: `http://localhost:8000/redoc`)

### Option B: One-Command Docker Compose

```bash
docker compose up --build
```

- Frontend: `http://localhost:8080`
- Backend API & OpenAPI Docs: `http://localhost:8000/docs`

---

## Demo Walkthrough (Golden A/B/C Scenario)

1. **Sign In**: Use the header Sign In form with one of the simulated demo accounts:
   - `demo_viewer` (read-only)
   - `demo_pharmacist` (read + AI assistant)
   - `demo_approver` (full access, including Demo Scenario & transfer approvals)
   - **Simulated Password**: configured via `MEDISYNC_DEMO_PASSWORD` in `.env` (or `MediSyncDockerDemo!2026` in Docker Compose).
2. **Launch Demo Scenario**: On **Overview**, click **Demo Scenario** (`POST /api/v1/demo/seed`) to reset the simulated dataset and open the 5-step walkthrough:
   - **Step 1 — Detect Facility A's Stockout**: `FAC-A` holds `5` usable units of `MED-X` (`~4.0 days` of supply, `CRITICAL`).
   - **Step 2 — Detect Facility B's Expiry Risk**: `FAC-B` holds `100` units of `MED-X` with an `AT_RISK` batch expiring before consumption.
   - **Step 3 — Propose B -> A Transfer**: Smart Redistribution proposes moving `MED-X` from `FAC-B` to `FAC-A` while retaining donor safety stock.
   - **Step 4 — Generate AI Explanation**: Inline AI explanation cites exact stock, demand trend, and transfer impact.
   - **Step 5 — Approve as Authorized Person**: Click **Approve Golden Transfer**, confirm in the focus-trapped dialog, and inspect the persisted entry in **Redistribution -> Transfer Approval Audit Log**.

---

## Testing & Verification

```bash
# Backend lint, type-check & pytest (>=90% coverage enforced)
cd backend && ruff check app tests scripts && black --check app tests scripts && mypy app tests scripts
cd backend && pytest --cov=app --cov-report=term-missing --cov-fail-under=90

# Frontend lint, type-check, Vitest (>=90% coverage) & production build
cd frontend && npm run lint && npm run format:check && npm run typecheck && npm run test:coverage && npm run build

# End-to-end Playwright + axe-core WCAG 2.2 AA & Lighthouse CI (100 accessibility)
cd frontend && npm run test:e2e && npm run lhci
```

---

## Security & Accessibility

- **Security** ([docs/SECURITY.md](docs/SECURITY.md)): Argon2id password hashing, HS256 JWT RBAC (`viewer`, `pharmacist`, `approver`), SlowAPI rate limiting, explicit CORS allowlist, security headers (CSP, HSTS, `X-Frame-Options`, `nosniff`), request size limits, and immutable transfer audit logging.
- **Accessibility (WCAG 2.2 AA)**: Semantic landmarks, skip-to-content link, `>= 4.5:1` contrast in light and dark modes, `>= 44px` touch targets, `prefers-reduced-motion` support, icon + text + color risk indicators, chart data-table toggle, `aria-live` announcements, focus-trapped modals, zero `axe-core` violations, and Lighthouse CI accessibility score `100`.
- **Performance** ([docs/PERFORMANCE.md](docs/PERFORMANCE.md)): Indexed queries, `O(1)` query-count tests, TTL caching with seed invalidation, GZip compression, and 50×200×2yr benchmarks.

---

## Limitations & Future Scope

- **Current Limitations**: Uses simulated data and single-node SQLite (`TTLCache` in-process); cold forecast computation across 10,000+ pairs runs synchronously on first request.
- **Future Scope**:
  - **Real HIS / ERP Integration**: HL7 FHIR / REST connectors for hospital pharmacy and national ERP inventory feeds.
  - **IoT Stock Sensing**: Automated bin-level weight/RFID telemetry for real-time consumption updates.
  - **Cold-Chain Tracking**: Continuous temperature-excursion monitoring during inter-facility transfers to dynamically adjust remaining shelf life.

---

## License

[MIT](LICENSE)

## Demo Mode (Simulated Data Only)

- Local development enables `MEDISYNC_DEMO_MODE=true` in `.env.example`, exposing `POST /api/v1/auth/demo-session` with a header role picker (`Continue as`: `viewer`, `pharmacist`, `approver`).
- Production deployments (`MEDISYNC_ENVIRONMENT=production`) reject `MEDISYNC_DEMO_MODE=true` at startup and require real password/JWT authentication via `POST /api/v1/auth/login`.
