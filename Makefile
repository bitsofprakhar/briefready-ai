# BriefReady AI — developer commands (Windows-friendly: uses backend/.venv if present)
.PHONY: help install dev-backend dev-frontend test test-backend test-frontend lint build up down logs clean

help:
	@echo "install        Install backend + frontend dependencies"
	@echo "dev-backend    Run FastAPI on http://127.0.0.1:8000 (reload)"
	@echo "dev-frontend   Run Vite on http://localhost:5173 (proxies /api to backend)"
	@echo "test           Run all backend + frontend tests"
	@echo "lint           Run ruff + eslint + typecheck"
	@echo "build          Production build of the frontend"
	@echo "up / down      Start / stop the Docker Compose production stack"

install:
	cd backend && python -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt || cd backend && .venv/bin/python -m pip install -r requirements-dev.txt
	cd frontend && npm install

dev-backend:
	cd backend && .venv/Scripts/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

dev-frontend:
	cd frontend && npm run dev

test-backend:
	cd backend && .venv/Scripts/python -m pytest

test-frontend:
	cd frontend && npm test

test: test-backend test-frontend

lint:
	cd backend && .venv/Scripts/python -m ruff check app tests
	cd frontend && npm run typecheck && npm run lint

build:
	cd frontend && npm run build

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

clean:
	rm -rf backend/.pytest_cache backend/.ruff_cache frontend/dist frontend/coverage
