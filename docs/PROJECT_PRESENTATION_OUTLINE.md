# EnterpriseOS — Academic & Technical Presentation Outline

1. **Title & Problem Statement (Slides 1–2):** Fragmented enterprise workflows + security risks of ungoverned LLM agents (prompt injection, privilege escalation, unauthorized tool execution).
2. **Design Philosophy (Slide 3):** *"AI agents propose; trusted backend services and human approvers validate and execute."* Modular monolith (`app.api` → `app.services` → `app.repositories`), fail-closed OPA & Redis.
3. **System & Security Architecture (Slides 4–5):** Present `docs/ARCHITECTURE_DIAGRAMS.md` (Trust boundaries, JWT/Argon2id, `ToolGateway`, `enterpriseos_runtime` least-privilege DB role, append-only `audit_logs`).
4. **Permission-Filtered Hybrid RAG (Slide 6):** SQL permission filtering before `pgvector` + `tsvector` RRF ranking, untrusted context delimiters, and low-confidence fallback.
5. **HITL Approvals & Durable Outbox (Slide 7):** `AccessRequest` → Manager/Admin `ApprovalDecision` (no self-approval) → `AccessProvisioningOutbox` (`FOR UPDATE SKIP LOCKED` + fencing tokens) → `OfflineMockAccessProvisioner` (`is_mock=True`).
6. **Live / Screenshot Walkthrough (Slide 8):** Show screenshots from `docs/assets/screenshots/` (Login, Command Center, Service Desk, RAG, Assistant, Manager Approvals, Research Analytics).
7. **Offline A/B/C Research Evaluation (Slides 9–10):** `60` synthetic tasks × `3` repetitions = `540` runs (`suite-c311aed358817072`), comparing Single-Agent (A) vs Ungoverned Multi-Agent (B) vs EnterpriseOS Governed (C), Wilson 95% CIs, Holm-Bonferroni McNemar tests.
8. **Production Hardening & Staging Validation (Slide 11):** Non-root read-only Docker images (`@sha256` pinned), `/run/secrets`, `nginx-tls.conf`, Prometheus `/metrics`, `db_backup.py`/`db_restore.py`, and Phase 7.4 `PASS WITH CONDITIONS`.
9. **Honest Limitations & Future Work (Slide 12):** Deterministic offline mock AI/embeddings, mock IAM provisioning (`provisioning_worker_enabled=False`), self-signed staging TLS, and roadmap to real IAM/LLM adapters.
