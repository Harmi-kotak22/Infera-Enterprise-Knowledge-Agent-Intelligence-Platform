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

Document management, RAG, evaluation, and agent capabilities remain subsequent
phases.