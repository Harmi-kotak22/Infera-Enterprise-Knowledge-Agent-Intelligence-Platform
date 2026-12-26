# Infera — System Architecture

## Overview

Infera is an enterprise knowledge and agent intelligence platform designed to provide grounded answers over domain-specific documents, evaluate RAG performance and support controlled AI workflows.

## Architecture

The application follows a modular monolith architecture maintained within a monorepo.

## Technology Stack

- Frontend: React, JavaScript and Vite
- Backend: Python and FastAPI
- Database: PostgreSQL
- Vector storage: pgvector
- ORM: SQLAlchemy
- Database migrations: Alembic
- Database hosting: Supabase
- Document storage: Supabase Storage

## Planned Backend Modules

- Identity and access management
- Document management and ingestion
- Retrieval-augmented generation
- Conversation management
- RAG evaluation
- Controlled AI agents

## Communication

The React frontend communicates with the FastAPI backend through versioned REST APIs.

The backend manages business logic, authorization, database access and AI provider integrations.

## Architectural Principles

- Separation of concerns
- Explicit module boundaries
- Secure configuration management
- Permission-aware data access
- Evaluation-driven AI development
- Automated testing
- Incremental implementation

## Architecture Decision Records

- ADR 0001: Monorepo repository strategy
- ADR 0002: Modular monolith architecture
- ADR 0004: Feature-first application organization

## Current Implementation Status

Phase 1 backend identity and organization management includes Supabase Auth
registration/login proxy endpoints, JWT access-token verification, self-service
profiles, organization CRUD, organization-scoped ADMIN/MEMBER authorization, and
membership management. The existing identity tables support these features, so
no schema migration is currently required.

Supabase Auth configuration is provided through backend environment variables.
JWTs signed with ES256/RS256 are verified against the project's public JWKS;
legacy HS256 tokens require `SUPABASE_JWT_SECRET`. The Supabase anon key is used
only for Auth API requests and no service-role key is required.

Document management and Phase 3 local indexing are implemented. Phase 4 Part 1
adds organization-scoped semantic retrieval inspection over compatible,
successfully indexed current document versions. Retrieval reuses the local
all-MiniLM-L6-v2 model and PostgreSQL/pgvector, with document authorization
applied within the ranked query. Phase 4 Part 2 adds owner-private organization
conversations, evidence-aware history, context-bounded grounded answers, and an
operator-disabled-by-default Gemini provider integration. Evaluation and agent
capabilities remain subsequent phases.

Phase 4 Part 3 adds the React AI Assistant for active organization members and
an administrator-only Retrieval Lab. The frontend calls the existing
owner-scoped conversation APIs and permission-aware retrieval inspection API
through the authenticated API client. Citation navigation requests fresh
authorized citation metadata and previews the exact stored document version.
Conversation messages, retrieved chunks, and citations are held in page memory
only; organization changes reset the scoped UI state. The backend does not yet
expose per-message execution diagnostics or citation excerpts, so the frontend
does not display those fields.