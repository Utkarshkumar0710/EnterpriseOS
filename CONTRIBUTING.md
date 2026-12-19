# Contributing to EnterpriseOS

## Development Workflow
1. Follow `docs/DEVELOPER_SETUP.md` to configure local Docker services, Python 3.12 `.venv`, and Node dependencies.
2. Never commit `.env`, `.local-demo-credentials.txt`, private keys, or real user data.
3. Preserve modular monolith boundaries (`app.api` → `app.services` → `app.repositories`/`app.models`; `app.agents`/`app.workflows` → `ToolGateway`).

## Quality Gates
All changes must pass before review:
- **Backend:** `ruff check .`, `mypy app`, `lint-imports`, `pytest -q`
- **OPA:** `opa test infrastructure/opa`
- **Frontend:** `npm run lint`, `npx tsc --noEmit`, `npx vitest run --maxWorkers=1 --no-file-parallelism`, `npm run build`
- **Compose:** `docker compose --env-file NUL -f infrastructure/docker/docker-compose.prod.yml --profile worker --profile ops --profile tls config --quiet`

## Versioning Strategy
EnterpriseOS follows Semantic Versioning (`MAJOR.MINOR.PATCH`), currently pre-1.0 (`0.x.y`) while real IAM connectors and external CA-signed production deployment remain gated on owner approval.

## License Status & Recommendation
No `LICENSE` file has been applied to this repository yet. For an academic portfolio or open-source release, **Apache-2.0** (explicit patent grant + enterprise friendliness) or **MIT** (minimal permissive) is recommended pending explicit owner selection.
