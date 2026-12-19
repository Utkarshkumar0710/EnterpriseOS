# Changelog

All notable milestones in EnterpriseOS are documented in this file.

## [0.7.5] — 2026-12-19 (Phases 7.0–7.5: Production Hardening, Staging & Release Prep)
- **Phase 7.5:** Updated architecture/developer documentation (`docs/`), added `CHANGELOG.md`, `CONTRIBUTING.md`, GitHub Actions CI workflow (`.github/workflows/ci.yml`), issue templates, and `PHASE_7_5_FINAL_ENGINEERING_RELEASE_REPORT.md`.
- **Phase 7.4:** Completed controlled staging validation (`PASS WITH CONDITIONS`) across `0001`–`0008` migrations, `frontend-tls` HTTPS/security headers, functional smoke tests, Prometheus `/metrics`, and backup/restore.
- **Phase 7.3:** Added `scripts/db_backup.py` & `scripts/db_restore.py`, `nginx-tls.conf`, structured JSON logging with secret/PII redaction (`app/core/logging.py`), Prometheus `/metrics` (`app/core/metrics.py`), advisory-locked `app.workers.maintenance`, expanded Redis rate limits, `/run/secrets` secret-file loading, and `@sha256` Docker image digest pinning.
- **Phase 7.2:** Implemented dedicated `app.workers.provisioning` (disabled by default), `GET /api/v1/health/ready`, bounded frontend approval polling, production Dockerfiles, and `docker-compose.prod.yml`.
- **Phase 7.1:** Implemented Alembic migration `0008_access_provisioning_outbox`, `provisioning_worker` OPA authorization, `OutboxLeaseService` (`FOR UPDATE SKIP LOCKED` + fencing tokens), `Provisioner` protocol + `OfflineMockAccessProvisioner`, and `ProvisioningWorkerService`.

## [0.6.7] — 2026-12-19 (Phase 6: Offline A/B/C Research Benchmark & Analytics)
- Implemented isolated `backend/evals/` benchmark suite (60 synthetic tasks, A/B/C adapters, 10 metrics with Wilson 95% CIs, reproducible runner/CLI, Admin `/admin/analytics` dashboard) and published `docs/RESEARCH_EVALUATION_REPORT_PHASE_6_7_2.md`.

## [0.5.5] — 2026-12-18 (Phase 5: Multi-Agent Orchestration, ToolGateway, OPA & HITL Approvals)
- Implemented LangGraph `StateGraph` with PostgreSQL checkpointing (`0006`), `ToolGateway` + OPA `enterpriseos.tools` & `enterpriseos.access`, Assistant UI, Access Requests, and Manager/Admin HITL Approvals (`0007`).

## [0.4.6] — 2026-12-17 (Phase 4: Knowledge Base & Permission-Filtered Hybrid RAG)
- Implemented `0004_knowledge`, PDF/TXT ingestion, `DeterministicOfflineEmbedder`, SQL-filtered Hybrid RAG (pgvector + `tsvector` RRF), and Knowledge/Policy UIs.

## [0.3.6] — 2026-12-17 (Phases 1–3: Foundation, Auth/RBAC & IT Service Desk)
- Implemented Docker dev infra, Argon2id + HS256 JWT + Redis rate limiting (`0001`–`0002`), IT Service Desk & Notifications (`0003`), and React Command Center UI.
