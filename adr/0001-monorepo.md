# ADR 0001: Adopt a Monorepo Repository Strategy

**Status:** Accepted

## Context

Infera consists of a React frontend, FastAPI backend, evaluation artifacts, infrastructure configurations and technical documentation.

The project is initially developed by a single engineer within a three-week development timeline.

## Alternatives

- Monorepo containing all application components.
- Separate repositories for frontend, backend and infrastructure.

## Decision

We will adopt a monorepo strategy, maintaining all application components within a single Git repository.

## Consequences

### Positive

- Simplified repository management.
- Coordinated frontend and backend changes.
- Centralized documentation and development workflows.
- Easier local development.

### Negative

- Repository size may increase over time.
- CI workflows may require path-based filtering as the project grows.
- Independent access control for individual components is more difficult.

## Future Considerations

Separate repositories may be introduced if independent team ownership or operational requirements justify the additional complexity.