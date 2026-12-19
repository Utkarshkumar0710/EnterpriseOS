# EnterpriseOS — Developer Setup Guide

## 1. Prerequisites
- **Docker Desktop** (Engine + Compose v2)
- **Python 3.12** (`>=3.12,<3.13`)
- **Node.js 20/22 LTS + npm**
- **Git**

## 2. Environment Configuration
1. Copy `.env.example` to `.env` at the repository root (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   ```
2. Replace `CHANGE_ME_...` placeholders in `.env` with strong local values for:
   - `JWT_SECRET_KEY` (>= 32 random chars)
   - `POSTGRES_PASSWORD` (used by `enterpriseos_app` migration role)
   - `DB_RUNTIME_PASSWORD` (used by `enterpriseos_runtime` least-privilege role)
   - `DATABASE_URL` and `MIGRATION_DATABASE_URL`
3. Keep offline defaults for local development:
   - `LLM_PROVIDER=mock`
   - `EMBEDDING_PROVIDER=local`
   - `PROVISIONING_WORKER_ENABLED=false`

## 3. Start Local Infrastructure
```powershell
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml up -d
docker compose --env-file .env -f infrastructure/docker/docker-compose.yml ps
```
All local ports bind strictly to `127.0.0.1` (`5432` PostgreSQL, `6379` Redis, `8181` OPA).

## 4. Backend Setup & Migrations
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\alembic.exe upgrade head
```

### Optional One-Time Demo Bootstrap (Development Only)
Creates synthetic demo accounts (`enterpriseos.local`) and writes random temporary passwords to git-ignored `.local-demo-credentials.txt`:
```powershell
.\.venv\Scripts\python.exe -m app.services.bootstrap_demo --confirm-local-bootstrap
```
Run the FastAPI server:
```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

## 5. Frontend Setup
```powershell
cd frontend
npm ci
npm run dev
```
Open `http://127.0.0.1:5173`. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.
