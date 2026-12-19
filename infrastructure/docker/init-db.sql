-- EnterpriseOS PostgreSQL initialization (Phase 1.2.1)
-- Enables required extensions on initial database creation.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
