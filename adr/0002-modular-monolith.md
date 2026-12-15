# ADR 0002: Adopt a Modular Monolith Architecture

**Status:** Accepted

## Context

Infera includes document management, permission-aware retrieval, RAG pipelines, evaluation and controlled agent workflows.

The initial implementation must remain manageable within a three-week development timeline while supporting future architectural evolution.

## Alternatives

- Traditional layered monolith.
- Modular monolith.
- Microservices architecture.

## Decision

We will adopt a modular monolith architecture using FastAPI.

Business capabilities will be organized into independent modules with explicit responsibilities and controlled interfaces.

All modules will initially run within a single backend application.

## Consequences

### Positive

- Reduced deployment and infrastructure complexity.
- Clear business module boundaries.
- Easier local development and debugging.
- Lower initial operational costs.
- Potential for selective service extraction in the future.

### Negative

- Modules share the same deployment lifecycle.
- Independent scaling is limited.
- Poorly enforced boundaries may introduce tight coupling.
- Resource-intensive workloads may affect other modules.

## Architectural Constraints

Modules must not directly modify data owned by unrelated modules. Cross-module communication should use defined interfaces.

## Future Considerations

Individual modules may be extracted into independent services when workload, scaling or operational requirements justify migration.