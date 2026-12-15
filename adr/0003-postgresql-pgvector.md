# ADR 0003: Adopt PostgreSQL with pgvector

**Status:** Accepted

## Context

Infera requires relational data storage, organization-level isolation, document permissions, document versioning, vector similarity search and reproducible RAG evaluation.

The initial implementation must minimize infrastructure complexity and operate within free-tier resource constraints.

## Alternatives

- PostgreSQL with a separate vector database.
- MongoDB with vector search.
- PostgreSQL with pgvector.

## Decision

Use Supabase-hosted PostgreSQL with pgvector as the primary database.

SQLAlchemy will manage application persistence, Psycopg will provide PostgreSQL connectivity, and Alembic will manage schema migrations.

Application tables will reside in a dedicated `infera` schema.

Supabase Auth will manage user identities, while Supabase Storage will store original document files.

## Consequences

### Positive

- Unified relational and vector storage.
- Reduced infrastructure complexity.
- Permission-aware retrieval using relational filters.
- Transactional consistency.
- Version-controlled database schema changes.

### Negative

- Relational and vector workloads share database resources.
- Vector indexing and retrieval require performance tuning.
- Managed free-tier resource limits may restrict scalability.
- Direct database access requires explicit authorization controls.

## Security Requirements

All application queries must enforce organization and document permissions where applicable. The application schema must not be directly exposed to frontend clients.

A restricted application database role will be introduced before production deployment.

## Future Considerations

Evaluate dedicated vector infrastructure only when measured retrieval performance or scaling requirements justify the additional complexity.