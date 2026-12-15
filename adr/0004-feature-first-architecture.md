# ADR 0004: Adopt Feature-First Application Organization

**Status:** Accepted

## Context

Infera contains multiple business capabilities, each requiring its own API contracts, business logic, persistence operations and tests.

A globally layered structure may scatter related functionality across multiple directories.

## Alternatives

- Global layer-first organization.
- Feature-first organization.
- Feature-first organization with internal technical layers.

## Decision

The backend will use feature-first modules with internal layers where required.

The React frontend will similarly organize feature-specific components, hooks and API operations within feature directories.

Shared infrastructure and genuinely reusable components will remain separate.

## Consequences

### Positive

- Clear feature ownership.
- Improved maintainability.
- Easier navigation and testing.
- Better support for future module extraction.

### Negative

- Requires discipline to maintain module boundaries.
- Some shared abstractions may emerge over time.
- Developers must understand both feature and layer responsibilities.

## Implementation Guidelines

Introduce directories and abstractions incrementally. Avoid creating unused layers or speculative interfaces.