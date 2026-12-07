# Tookie

AI assistant and workflow runner for loan portal operations.

## Folder Ownership

- `frontend/` — Chat UI, full-screen chat page, side panel, and screen navigation
- `backend/` — Server, knowledge base, LLM integration, and loan/DB APIs (Python, FastAPI; setup and run steps in `backend/README.md`)
- `contracts/` — Shared API and workflow schemas
- `docs/` — Architecture notes and setup documentation (start with [`docs/database.md`](docs/database.md) to set up the test database)

## Git Workflow

- `main` — Production-ready releases
- `develop` — Integration branch
- `feature/*` — Feature branches created from `develop`
