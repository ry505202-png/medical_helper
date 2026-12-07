.PHONY: install dev lint test coverage seed

PYTHON ?= python
VENV_DIR := backend/.venv
VENV_BIN := $(VENV_DIR)/bin
ifeq ($(OS),Windows_NT)
	VENV_BIN := $(VENV_DIR)/Scripts
endif
VENV_PY := $(VENV_BIN)/python
VENV_PIP := $(VENV_BIN)/pip

install:
	@if [ ! -d "$(VENV_DIR)" ]; then $(PYTHON) -m venv $(VENV_DIR); fi
	$(VENV_PIP) install --upgrade pip
	$(VENV_PIP) install -r backend/requirements.txt -r backend/requirements-dev.txt
	cd frontend && npm ci
	@if [ -d ".git" ]; then $(VENV_BIN)/pre-commit install; fi

dev:
	@echo "Starting MediSync backend (http://localhost:8000) and frontend (http://localhost:5173)..."
	(cd backend && ../$(VENV_BIN)/uvicorn app.main:app --reload --host 127.0.0.1 --port 8000) & \
	(cd frontend && npm run dev -- --host 127.0.0.1 --port 5173) & \
	wait

seed:
	cd backend && ../$(VENV_BIN)/python -m app.services.seed --seed 42

lint:
	cd backend && ../$(VENV_BIN)/ruff check app tests
	cd backend && ../$(VENV_BIN)/black --check app tests
	cd backend && ../$(VENV_BIN)/mypy app tests
	cd frontend && npm run lint
	cd frontend && npm run format:check
	cd frontend && npm run typecheck

test:
	cd backend && ../$(VENV_BIN)/pytest
	cd frontend && npm run test

coverage:
	cd backend && ../$(VENV_BIN)/pytest --cov=app --cov-report=term-missing --cov-fail-under=90
	cd frontend && npm run test:coverage

