# Contributing to MediSync

Thank you for contributing to **MediSync**. All contributions must adhere to the repository's quality, security, accessibility, and simulated-data-only standards.

## Development Setup

```bash
make install
make seed
make dev
```

## Required Checks Before Opening a Pull Request

1. **Backend Lint, Format & Type-Check**
   ```bash
   cd backend
   ruff check app tests scripts
   black --check app tests scripts
   mypy app tests scripts
   ```
2. **Backend Tests & Coverage (>= 90%)**
   ```bash
   cd backend
   pytest --cov=app --cov-report=term-missing --cov-fail-under=90
   ```
3. **Frontend Lint, Format, Type-Check & Coverage (>= 90%)**
   ```bash
   cd frontend
   npm run lint
   npm run format:check
   npm run typecheck
   npm run test:coverage
   ```
4. **Accessibility & End-to-End**
   ```bash
   cd frontend
   npm run build
   npm run test:e2e
   npm run lhci
   ```

## Guardrails

- **Simulated Data Only**: Never commit real patient, clinical, or production supply-chain data.
- **Human-in-the-Loop**: Stock redistribution proposals must always require explicit human approval (`approver` role) and never auto-execute.
- **No Secrets**: Never commit `.env` files, API keys, or tokens. Use `.env.example` with safe placeholders.
