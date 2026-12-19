# EnterpriseOS — API Reference

**Base Prefix:** `/api/v1` (except `/metrics`, which is internal-only at root `/metrics`)  
**Authentication:** `Authorization: Bearer <access_token>` (in-memory JWT; no cookies or `localStorage`).  
**Error Format:** JSON `{"detail": "<sanitized message>", "code": "<machine_error_code>"}` (HTTP `429` includes `Retry-After` header; OPA/Redis outages fail closed with `503`).

---

## 1. Health & Observability
- `GET /api/v1/health/live` — Unauthenticated liveness probe (`200 {"status": "ok"}`).
- `GET /api/v1/health/ready` — Readiness probe checking shutdown state, PostgreSQL, Redis, and OPA (`200` ready / `503` not_ready).
- `GET /metrics` — Internal Prometheus 0.0.4 text exposition (excluded from public Nginx `/api/` proxy).

## 2. Authentication (`/api/v1/auth`)
- `POST /api/v1/auth/login` — Email/password login (rate-limited by IP & hashed email).
- `POST /api/v1/auth/refresh` — Single-use refresh token rotation with reuse family revocation (rate-limited by IP).
- `POST /api/v1/auth/logout` / `logout-all` — Revoke current or all sessions.
- `GET /api/v1/auth/me` — Authenticated user profile.
- `POST /api/v1/auth/change-password` — Password update + session revocation (rate-limited by user & IP).

## 3. Users, Roles & Departments
- `GET /api/v1/users` (`active_only`, `search`, pagination), `POST /api/v1/users` (Admin), `PATCH /api/v1/users/{user_id}` (Admin).
- `GET /api/v1/roles`, `GET /api/v1/departments`.

## 4. IT Service Desk & Notifications
- `POST /api/v1/tickets` (rate-limited), `GET /api/v1/tickets`, `GET /api/v1/tickets/{ticket_id}`
- `PATCH /api/v1/tickets/{ticket_id}/assign`, `/priority`, `/status`
- `POST /api/v1/tickets/{ticket_id}/comments` (rate-limited; `is_internal` visible only to IT Admins), `GET /api/v1/tickets/{ticket_id}/events`
- `GET /api/v1/notifications`, `POST /api/v1/notifications/{id}/read`, `POST /api/v1/notifications/read-all`

## 5. Knowledge Base, Hybrid RAG & Policies
- `POST /api/v1/documents` (Admin multipart PDF/TXT upload, rate-limited)
- `GET /api/v1/documents`, `GET /api/v1/documents/{document_id}`, `GET /api/v1/documents/{document_id}/permissions`
- `PUT /api/v1/documents/{document_id}/permissions` (Admin), `POST /api/v1/documents/{document_id}/archive` (Admin)
- `POST /api/v1/knowledge/query` (permission-filtered Hybrid RAG + RRF, rate-limited)
- `GET /api/v1/policies`, `POST /api/v1/policies`, `PUT /api/v1/policies/{policy_id}`

## 6. Multi-Agent Assistant (`/api/v1/assistant`)
- `POST /api/v1/assistant/messages` — Synchronous LangGraph turn routed through `ToolGateway` + OPA (rate-limited).
- `GET /api/v1/assistant/conversations`, `GET /api/v1/assistant/conversations/{id}/messages`, `GET /api/v1/assistant/workflows/{id}`

## 7. Access Requests & Human Approvals
- `GET /api/v1/access-requests/resources`, `POST /api/v1/access-requests`, `GET /api/v1/access-requests`, `GET /api/v1/access-requests/{id}`
- `GET /api/v1/approvals`, `GET /api/v1/approvals/{id}`, `POST /api/v1/approvals/{id}/decision` (Manager/Admin, non-self, OPA-authorized, rate-limited; uses `OfflineMockAccessProvisioner` with `is_mock=True`).

## 8. Research Analytics (`/api/v1/research`, Admin-only)
- `GET /api/v1/research/suites`, `GET /api/v1/research/suites/{suite_id}`, `GET /api/v1/research/suites/{suite_id}/runs`
