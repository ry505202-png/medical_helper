# MediSync — Workspace Rules

All work in this repository must follow these rules without exception.

## Project Overview

**MediSync** is an AI medicine supply intelligence platform that predicts stockouts, flags expiry risk, recommends redistribution between healthcare facilities, and generates procurement plans, **using simulated data only** (never real patient, clinical, or production supply-chain data).

---

## 1. Code Quality

- **Strict typing everywhere:**
  - Python: full type hints on all functions, methods, variables where non-obvious, and return types; pass strict static type checking (e.g., `mypy` / `pyright`).
  - Frontend: TypeScript with `"strict": true` (no implicit `any`, no unchecked bypasses).
- **Small, single-purpose functions:** Keep functions concise, modular, and focused with shallow nesting and early returns; avoid duplicated logic.
- **No dead code:** Remove unused imports, variables, unreachable branches, commented-out code, and obsolete files.
- **Docstrings:** Every public function, class, and module must have a clear docstring explaining purpose, parameters, and return values.
- **Formatting & linting:** `ruff`, `black`, `eslint`, and `prettier` must be configured in the project and passing with zero errors or warnings.

## 2. Security

- **Input validation:** Validate all external/API inputs and configuration with **Pydantic** models (strict schemas, bounds, and types).
- **No secrets in code:** Never hardcode API keys, tokens, passwords, or credentials. Load secrets from environment variables via `.env` (gitignored) and document every required variable with safe placeholders in `.env.example`.
- **Database safety:** Use **parameterized queries only** (or ORM query builders with bound parameters). Never construct SQL via string concatenation or f-strings.
- **CORS:** Enforce an explicit **CORS allowlist** (no wildcard `*` origins in production/default configs).
- **Rate limiting:** Apply rate limiting to API endpoints to protect against abuse.
- **Security headers:** Set standard HTTP security headers (e.g., `X-Content-Type-Options`, `X-Frame-Options`, `Content-Security-Policy`, `Referrer-Policy`, `Strict-Transport-Security` where applicable).
- **Safe logging:** Never log sensitive data (secrets, tokens, credentials, PII, raw auth headers).
- **Pinned dependencies:** Pin exact/deterministic versions for all backend and frontend dependencies (`requirements.txt` / lockfiles / `package-lock.json` or `pnpm-lock.yaml`).

## 3. Efficiency & Performance

- **Vectorized computation:** Use **vectorized `pandas` / `numpy`** operations for analytics, forecasting, and risk calculations; avoid slow Python row-by-row loops over datasets.
- **No N+1 queries:** Eager-load relationships or batch queries; never query inside a loop over records.
- **Database indexes:** Define explicit DB indexes on foreign keys, filter/sort columns (e.g., facility, medicine, expiry date, timestamp), and common query paths.
- **Caching:** Cache expensive forecasts and aggregation results with appropriate invalidation/TTL.
- **Pagination:** Paginate all list/collection API endpoints (with bounded page sizes).
- **Frontend code splitting:** Lazy-load frontend routes/views to minimize initial bundle size.

## 4. Testing

- **Unit tests required:** Every module must ship with comprehensive unit tests.
- **Coverage target:** Maintain **90%+ test coverage** across modules.
- **Mandatory edge cases:** Explicitly test boundary and failure conditions, including:
  - Zero stock (`0` units on hand)
  - Zero consumption (`0` usage / demand rate)
  - Expired stock (already past expiry date)
  - Empty data (empty tables, empty DataFrames, missing history)

## 5. Accessibility (WCAG 2.2 AA)

- **Standard:** All UI components and pages must conform to **WCAG 2.2 Level AA**.
- **Semantic HTML:** Use proper landmarks (`<main>`, `<nav>`, `<header>`, `<section>`), headings hierarchy, `<button>`, `<table>`, and `<label>` elements rather than clickable `<div>`/`<span>` elements.
- **Keyboard navigation:** All interactive controls must be fully operable via keyboard with visible focus indicators and logical tab order.
- **ARIA labels:** Provide accurate `aria-label`, `aria-labelledby`, `aria-describedby`, and live-region attributes where needed.
- **Color contrast:** Ensure at least a **4.5:1** contrast ratio for normal text (3:1 for large text and UI components).
- **Never color-only meaning:** Always pair color indicators (e.g., stockout/expiry severity) with text labels, icons, or patterns.
- **Reduced motion:** Respect `@media (prefers-reduced-motion: reduce)` for all animations and transitions.

## 6. Problem Alignment & Safety Guardrails

- **Core feature mapping:** Every feature, endpoint, module, and UI view must explicitly map to at least one of the 5 core features:
  1. **Predictive Stockout** — Forecasting days-of-supply and upcoming shortage risks.
  2. **Expiry Intelligence** — Detecting near-expiry / expired inventory and waste risk.
  3. **Smart Redistribution** — Recommending stock transfers from surplus facilities to shortage/at-risk facilities.
  4. **Procurement Planning** — Generating optimal reorder quantities, timing, and supplier/order plans.
  5. **AI Decision Intelligence** — Synthesizing alerts, explanations, scenario trade-offs, and prioritized recommendations.
- **Human-in-the-loop transfers:** All stock redistribution recommendations are **PROPOSALS requiring explicit human approval** — transfers must **never** be auto-executed without an explicit human approval step.
- **Simulated data only:** All datasets, generators, seeds, and fixtures must represent simulated data only.

## 7. Verification Workflow (Mandatory After Every Task)

After completing each task, you must run and verify all applicable checks before concluding, and report the exact results in your final response:

1. **Lint & formatting check:** `ruff`, `black --check`, `eslint`, `prettier --check`
2. **Type-check:** Python type checker (`mypy` / `pyright`) and `tsc --noEmit`
3. **Tests & coverage:** Run the full relevant test suite (e.g., `pytest` with coverage, frontend test runner) and report pass/fail counts and coverage.
