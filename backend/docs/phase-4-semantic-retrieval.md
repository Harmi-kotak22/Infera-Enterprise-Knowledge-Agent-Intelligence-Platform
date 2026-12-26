# Phase 4 Part 1: Semantic retrieval

Semantic retrieval is implemented in `app.modules.rag.retrieval`. It reuses the
local Sentence Transformers model, tokenizer, document visibility predicate,
organization membership dependencies, and indexing tables from the existing
modules. The API does not send queries or private document content to an external
embedding service.

## Inspection API

All requests require a Supabase Bearer token and active `ADMIN` membership in the
organization in the URL. Platform-admin status alone does not grant access.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/organizations/{organization_id}/retrieval/inspect` | Retrieve and inspect authorized semantic matches |

Example request:

```json
{
  "query": "What is the annual data retention period?",
  "top_k": 5,
  "minimum_similarity": null,
  "search_mode": "EXACT",
  "configuration_id": null,
  "document_ids": null,
  "metadata_filters": {
    "document_category": null,
    "document_tags": []
  }
}
```

`configuration_id: null` uses the current organization default. Administrators
may select another configuration to inspect an experiment; members calling the
reusable retrieval service are limited to the organization default. Top-K is
1–20 (default 5), and the optional cosine similarity threshold ranges from -1
to 1. No threshold is applied by default. Document IDs are limited to 100 and
must be unique. Supported metadata filters are document category and tags.

Responses include ranked chunk content, cosine distance and similarity,
document and exact-version identifiers, indexing run/configuration lineage,
source pages and cleaned-text source spans, token/character counts, model and
tokenizer revisions, effective options, result count, and query/database/total
durations. They never include raw embedding vectors or the query text in
diagnostic metadata. An empty result has `result_count: 0` and
`diagnostics.empty_reason: "NO_COMPATIBLE_AUTHORIZED_CONTENT"`.

Validation and operational failures use a safe `detail` object with a stable
`code` and user-safe `message`; database/model exception details are not
returned. Authentication, membership, and role failures use the shared
application dependencies.

## Authorization and index selection

Authorization is enforced inside the ranked SQL query, before Top-K selection.
The query scopes every joined indexing record to the organization, applies the
shared document visibility predicate (including explicit restricted-document
grants for members), and excludes archived/deletion-pending documents. Only the
document's exact current version is eligible.

Runs must be `READY`, match the selected configuration snapshot and current
model/tokenizer revisions, and have persisted page, chunk, and embedding counts
consistent with their recorded totals. For each current document version and
selected configuration, the most recently created compatible complete run is
chosen deterministically. Historical or incompatible runs are not silently
substituted.

The database orders by pgvector cosine distance ascending and chunk ID as a
stable tie-breaker. Similarity is reported as `1 - cosine_distance`. Exact
search is the default and locally disables PostgreSQL index scans for its
transaction so pgvector computes a sequential exact baseline. `APPROXIMATE`
allows the configured HNSW index to be used; its response sets
`diagnostics.exhaustive` to false and marks that filters may underfill Top-K.
Neither mode exposes counts or diagnostic data from unauthorized documents.

## Query embedding and configuration

The service conservatively normalizes Unicode to NFC, line endings and
horizontal whitespace while preserving case, identifiers, and numeric values.
It uses the same cached tokenizer and CPU-only all-MiniLM-L6-v2 model as
indexing, checks the actual token count including special tokens before
inference, and rejects input beyond the effective 256-token sequence limit
without truncation. Embedding vectors are normalized 384-dimensional vectors.
Inference uses a bounded per-process semaphore and runs in FastAPI's synchronous
route threadpool rather than blocking the async event loop.

| Environment variable | Default | Description |
|---|---:|---|
| `RETRIEVAL_MAX_QUERY_CHARACTERS` | `4000` | Maximum normalized or incoming query characters |
| `RETRIEVAL_EMBEDDING_CONCURRENCY` | `2` | Maximum concurrent query inferences per API worker |

Model revision, tokenizer revision, cache directory, device, and maximum input
length reuse `INDEXING_MODEL_REVISION`, `INDEXING_TOKENIZER_REVISION`,
`INDEXING_MODEL_CACHE_DIR`, `INDEXING_DEVICE`, and
`INDEXING_MAX_SEQUENCE_TOKENS`. The local model is loaded once per process
through the existing embedding model cache.

## Limitations

- The inspection endpoint is administrator-only. The service accepts the shared
  document access context for future authorized member-facing RAG endpoints.
- Search is cosine-only; hybrid search, reranking, query expansion, and answer
  generation are not included.
- Approximate HNSW search can return fewer than Top-K after authorization and
  filters; the response explicitly identifies this limitation.
- Exact mode is an operational PostgreSQL planner setting, not a separately
  materialized exhaustive diagnostic/count query.
- There is no schema migration or new runtime dependency for this phase.
