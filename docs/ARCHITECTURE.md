# MediSync — System Architecture

> **Simulated Data Notice:** MediSync operates exclusively on simulated facility, medicine, batch, and consumption datasets. No real patient, clinical, or production supply-chain data is used.

## One-Page Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Frontend Layer (React + TypeScript Strict + WCAG 2.2 AA)"]
        UI["Lazy-Loaded Views: Dashboard / Stockouts / Expiry / Transfers / Procurement / AI Advisor"]
        A11Y["Semantic HTML, Keyboard Nav, ARIA Live Regions, 4.5:1 Contrast, Reduced Motion"]
        API_Client["Typed Fetch Client & Query Hooks"]
        UI --> A11Y
        UI --> API_Client
    end

    subgraph Edge["API & Security Gateway (FastAPI)"]
        SecMW["Security Headers, Explicit CORS Allowlist, Rate Limiter, Redacted Logging"]
        Pydantic["Strict Pydantic v2 Request/Response Schemas & Bounded Pagination"]
        Routes["Versioned REST Routers (/api/v1/*)"]
        SecMW --> Pydantic --> Routes
    end

    subgraph Pipeline["Intelligence Pipeline (Vectorized Pandas / NumPy + TTL Cache)"]
        direction LR
        D["1. Simulated Data Loader"]
        F["2. Predictive Stockout Forecast"]
        R["3. Expiry & Shortage Risk Scoring"]
        M["4. Smart Redistribution Matching"]
        P["5. Procurement Planning"]
        AI["6. AI Decision Intelligence Explanation"]
        D --> F --> R --> M --> P --> AI
    end

    subgraph HumanGate["Human-in-the-Loop Safety Gate"]
        Proposal["Transfer Proposal (Status: PENDING)"]
        Review{"Explicit Human Approval"}
        Approved["APPROVED (Ready for Dispatch)"]
        Rejected["REJECTED (Logged with Rationale)"]
        Proposal --> Review
        Review -->|Approve| Approved
        Review -->|Reject| Rejected
    end

    subgraph Storage["Persistence & Caching Layer"]
        DB[("Relational DB (SQLAlchemy 2.0 Parameterized Queries + Indexes)")]
        Cache[("In-Memory TTL Forecast Cache")]
    end

    API_Client -->|HTTPS / JSON| SecMW
    Routes --> D
    Routes --> Review
    F <--> Cache
    R <--> Cache
    M --> Proposal
    D <--> DB
    P --> DB
    AI <--> DB
    Approved --> DB
    Rejected --> DB
```

## Core Feature Mapping

| Component / Stage | Core Feature | Responsibility |
| :--- | :--- | :--- |
| Demand Forecasting (`forecast.py`) | **1. Predictive Stockout** | Vectorized rolling/weighted demand rate, days-of-supply, and stockout date projection. |
| Batch Risk Engine (`risk_scoring.py`) | **2. Expiry Intelligence** | Vectorized FEFO expiry windows, expired-unit quarantine flags, and waste-value scoring. |
| Transfer Matcher (`redistribution.py`) | **3. Smart Redistribution** | Matches surplus expiring/overstocked batches to deficit facilities; creates `PENDING` proposals only. |
| Reorder Planner (`procurement.py`) | **4. Procurement Planning** | Computes net deficit after approved transfers, safety stock, and optimal reorder quantities. |
| Decision Advisor (`ai_intelligence.py`) | **5. AI Decision Intelligence** | Synthesizes plain-language alerts, trade-off explanations, and prioritized action queues. |
| Approval Endpoints (`/transfers/{id}/review`) | **Safety Guardrail** | Enforces explicit human approval/rejection before any transfer leaves `PENDING` state. |
