# MediSync — Security Architecture & Threat Model

> **Simulated Data Notice:** MediSync operates exclusively on simulated healthcare facility, medicine, inventory, and consumption datasets (`MEDISYNC_SIMULATED_DATA_ONLY=true`). No real patient, clinical, PII, or production supply-chain data is processed or stored.

## 1. Protected Assets & Trust Boundaries

1. **Redistribution Approval State (`transfer_proposals`, `transfer_audit_logs`):**
   - Transfers are strictly human-approved proposals (`PENDING -> APPROVED | REJECTED`). No endpoint auto-executes inventory mutations.
2. **Authentication & RBAC State (`users`, JWT Signing Key):**
   - Passwords are stored exclusively as **Argon2id** hashes (`argon2-cffi`).
   - Short-lived **HS256 JWT** tokens carry `sub`, `role` (`viewer`, `pharmacist`, `approver`), `iat`, and `exp`.
3. **Configuration Secrets (`MEDISYNC_JWT_SECRET_KEY`, `MEDISYNC_GEMINI_API_KEY`):**
   - Loaded via Pydantic `SecretStr` from `.env` / environment variables; never hardcoded in source or committed to VCS.
4. **LLM Boundary (Gemini REST API & Natural-Language Assistant):**
   - Untrusted user queries are isolated from system instructions, screened for injection attempts, and LLM responses are numerically validated against model context.

### RBAC Access Matrix

| Endpoint | Public | `viewer` | `pharmacist` | `approver` |
| :--- | :---: | :---: | :---: | :---: |
| `GET /health`, `GET /api/v1/health` | Yes | Yes | Yes | Yes |
| `POST /api/v1/auth/login` | Yes | Yes | Yes | Yes |
| `GET /api/v1/auth/me`, `GET /api/v1/audit-logs` | No | Yes | Yes | Yes |
| `GET /api/v1/stockout-risks`, `GET /api/v1/expiry-risks` | No | Yes | Yes | Yes |
| `GET /api/v1/transfer-proposals`, `GET /api/v1/procurement-recommendations` | No | Yes | Yes | Yes |
| `GET /api/v1/explanations/{risk_id}`, `POST /api/v1/assistant` | No | Yes | Yes | Yes |
| `POST /api/v1/transfer-proposals/generate` | No | No (`403`) | No (`403`) | **Yes** |
| `POST /api/v1/transfer-proposals/{id}/approve`, `/reject` | No | No (`403`) | No (`403`) | **Yes** |

---

## 2. STRIDE Threat Model & Implemented Controls

| Threat Category | Attack Vector | Mitigation in MediSync |
| :--- | :--- | :--- |
| **Spoofing** | Forged identity headers (`X-User-Role`), expired/tampered JWTs, brute-force logins | HS256 JWT verification (`require_authenticated_user`), DB active-user cross-check, Argon2id password hashing, `slowapi` rate limiting (`120/minute` default). |
| **Tampering** | SQL injection, oversized JSON bodies, unvalidated payloads, extra role fields in requests | Parameterized SQLAlchemy 2.0 ORM queries only; strict Pydantic v2 models (`extra="forbid"`, `Enum` validation, `min_length`/`max_length`, bounded pagination `<= 100`); `RequestSizeLimitMiddleware` (`413` above `MEDISYNC_MAX_REQUEST_BYTES`, default `65536` bytes). |
| **Repudiation** | Disputed or untracked transfer approvals/rejections | Immutable `transfer_audit_logs` table recording `proposal_id`, `action`, `actor_id`, `actor_role`, `previous_status`, `new_status`, `note`, and UTC timestamp, plus structured operational audit logs. |
| **Information Disclosure** | Stack traces in 500 errors, secrets in logs, missing security headers, wildcard CORS | Global `500` handler returning generic `{"detail": "An internal error occurred."}`; `SensitiveDataFilter` redacting credentials; `SecurityHeadersMiddleware` (`Content-Security-Policy`, `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`); explicit CORS allowlist rejecting `*`; Gemini API key sent via `x-goog-api-key` header (never in URL). |
| **Denial of Service** | Request flooding, huge HTTP bodies, expensive forecast recomputation | `slowapi` rate limiting (`429`), `RequestSizeLimitMiddleware` (`413`), bounded pagination, TTL caching on forecasts/expiry/explanations, and vectorized NumPy/Pandas execution. |
| **Elevation of Privilege** | `viewer` or `pharmacist` approving transfers, client-asserted `role` on login, prompt injection bypassing approval | `require_approver_identity` strictly enforces `UserRole.APPROVER`; `LoginRequest` forbids extra fields; `detect_prompt_injection` blocks override/bypass/exfiltration/SQL probes on `POST /api/v1/assistant`; numeric grounding (`validate_numeric_grounding`) rejects fabricated LLM figures. |

---

## 3. Security Verification Results

- **Static Analysis (`bandit -r app`):** `0` issues across `5,941` lines of Python (`0` skipped lines).
- **Dependency Audit (`pip-audit -r requirements.txt -r requirements-dev.txt`):** `No known vulnerabilities found` across all pinned backend dependencies.
- **Automated Security Tests (`backend/tests/test_security.py`):** Verifies Argon2id hashing, expired/forged/disabled-user JWT rejection (`401`), role escalation blocking (`403`/`422`), SQL & prompt-injection defenses, `413` request size cap, HSTS/CSP/`nosniff` headers, and generic `500` error handling.

## Demo Mode Guardrails

- `MEDISYNC_DEMO_MODE` defaults to `false` and is **rejected at startup** if `MEDISYNC_ENVIRONMENT=production`.
- `POST /api/v1/auth/demo-session` is rate-limited (`30/minute`), accepts only the strict `UserRole` enum (`viewer`, `pharmacist`, `approver`), returns `404` when demo mode is off, and never logs tokens.
- Backend RBAC (`viewer` read-only, `approver` required for transfer approval/rejection) and immutable audit logging remain enforced in demo mode.
