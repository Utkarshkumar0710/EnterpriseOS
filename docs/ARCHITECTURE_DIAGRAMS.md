# EnterpriseOS — Architecture Diagrams

Editable Mermaid diagrams reflecting the verified EnterpriseOS implementation.

---

## 1. Overall System Architecture

```mermaid
flowchart LR
    Users["Employee / Manager / Admin"] -->|"HTTPS (TLS / Nginx)"| FE["React + Vite Frontend"]
    FE -->|"/api/v1/*"| API["FastAPI Modular Monolith"]
    API --> DB[("PostgreSQL 16 + pgvector")]
    API --> REDIS[("Redis 7.4 (Auth + Rate Limits)")]
    API --> OPA["Open Policy Agent 1.0"]
    API -->|"LangGraph + AsyncPostgresSaver"| GW["ToolGateway"]
    GW -->|"OPA + Domain Services"| API
    WORKER["Provisioning Worker (Disabled by Default)"] -->|"SKIP LOCKED Outbox + OPA"| DB
    WORKER --> OPA
```

---

## 2. Multi-Agent Orchestration

```mermaid
flowchart TD
    REQ["POST /api/v1/assistant/messages"] --> AUTH["JWT + ActorContext + Rate Limit"]
    AUTH --> WF["WorkflowService (AsyncPostgresSaver)"]
    WF --> ROUTER["Orchestrator / Intent Router"]
    ROUTER -->|"Policy / Docs"| KA["knowledge_agent"]
    ROUTER -->|"IT Issues"| IT["it_support_agent"]
    ROUTER -->|"Software / Access"| AR["access_request_agent"]
    KA -->|"knowledge.query"| GW["ToolGateway (Forged-Identity Check + OPA)"]
    IT -->|"tickets.create / list_own / get_own"| GW
    AR -->|"access.list_resources / create_request"| GW
    GW --> SVC["Trusted Domain Services + AuditService"]
```

---

## 3. RAG Retrieval & Permission Enforcement

```mermaid
flowchart LR
    Q["User Query + ActorContext"] --> RL["Redis Rate Limit"]
    RL --> SQL["SQL Permission Filter (public / dept / role / user)"]
    SQL --> VEC["pgvector Cosine Similarity (384-dim)"]
    SQL --> FTS["PostgreSQL tsvector GIN Full-Text Search"]
    VEC --> RRF["Reciprocal Rank Fusion (RRF)"]
    FTS --> RRF
    RRF --> GATE{"Vector Score >= rag_min_similarity_score?"}
    GATE -->|"No"| FALLBACK["Safe Low-Confidence Fallback"]
    GATE -->|"Yes"| CTX["Untrusted Context Framing + Grounded Synthesis + Citations"]
```

---

## 4. Human Approval & Provisioning Lifecycle

```mermaid
flowchart LR
    EMP["Employee / access_request_agent"] -->|"POST /access-requests"| PENDING["AccessRequest + ApprovalRequest (pending)"]
    PENDING -->|"Manager / Non-Self Admin"| OPA_DEC["OPA enterpriseos.access (access.decide)"]
    OPA_DEC -->|"Allowed"| DEC["Immutable ApprovalDecision (DB Trigger)"]
    DEC -->|"Tx1 Atomic Commit"| OUTBOX["AccessProvisioningOutbox (pending)"]
    OUTBOX -->|"Disabled by default / Sync Mock or Worker"| PROV["OfflineMockAccessProvisioner (is_mock=True)"]
    PROV --> GRANT["AccessGrant + Notification + AuditLog"]
```

---

## 5. Security & Policy Enforcement

```mermaid
flowchart TB
    subgraph Untrusted["Untrusted Zone"]
        U["Browser / User Input"]
        M["LLM / Agent Arguments"]
        D["Uploaded PDF/TXT Content"]
    end
    subgraph Trusted["Trusted Backend Zone"]
        API["FastAPI + Argon2id/JWT + Redis Rate Limiter"]
        TG["ToolGateway (Schema + Identity Stripping)"]
        OPA["OPA Rego (Fail-Closed 403/503)"]
        DB[("PostgreSQL (enterpriseos_runtime + Append-Only Audit)")]
    end
    U -->|"HTTPS + Bearer JWT"| API
    M -->|"No user_id/roles allowed"| TG
    D -->|"Untrusted Delimiters + SQL Filter"| TG
    API --> OPA
    TG --> OPA
    API --> DB
```
