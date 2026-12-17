# Contributing to DevPilot

Thank you for your interest in contributing to **DevPilot** (`singhsharman2907-afk/DevPilot`).

## Development Workflow

1. Fork or branch from `main`.
2. Install backend dependencies in `backend/.venv` and run `ruff check app tests` and `pytest -v`.
3. Install frontend dependencies in `frontend/` and verify `npm run build` passes cleanly.
4. Ensure no `.env` files, API keys, or access tokens are committed.
5. Open a pull request against `main` so GitHub Actions CI can validate backend lint, tests, and the frontend production build.
