# Phase 4 Part 2: Grounded conversations

The conversations module combines the Phase 4 Part 1 permission-aware vector
retriever with local conversational query resolution, bounded context building,
and optional structured Gemini generation. Conversation APIs are available to
active organization members, but every conversation is private to its owner.
An organization administrator or platform administrator cannot inspect another
person's conversations.

## Database migration

Revision `d4a9c2e7b610` adds:

- `conversations` and `conversation_messages`, with composite owner and tenant
  foreign keys and request-id uniqueness for user submissions.
- `rag_executions` for effective query, retrieval/configuration lineage,
  provider/model settings and usage, stage timing, status, and safe error codes.
- `rag_execution_evidence` for every retrieved chunk, rank, score, selected
  context state, and immutable source IDs. Chunk references become nullable on
  source deletion; only source identifiers, page numbers, scores, and execution
  metadata remain, never copied chunk excerpts.
- `message_citations`, linked to an assistant response and its persisted
  execution evidence using tenant-safe foreign keys.
- Database triggers that clear assistant answer text and citations when its
  evidence is archived/deleted, a restricted-document grant is revoked, or the
  owner's organization membership is removed/demoted. Existing indexes and
  document records are not deleted by these triggers.

Apply the migration from `backend/`:

```bash
source ~/.venvs/infera/bin/activate
python -m alembic upgrade head
```

The migration has been rendered through Alembic's offline SQL mode; it has not
been applied to a live database as part of this change.

## Provider setup and privacy

Generation is disabled by default. Configure the backend environment only after
the organization approves sending the relevant user question, bounded recent
conversation history, and authorized retrieved document excerpts to Gemini.
The Google GenAI SDK sends those request contents to Google's external service;
provider retention, processing, and regional handling remain subject to the
operator's Google agreement and policies. Do not enable this for data whose
policy prohibits external processing. The API key remains exclusively in
backend settings and is never returned to the frontend or logged.

The provider model name is intentionally not hardcoded. Supply a model name
currently available to the configured API key.

| Environment variable | Default | Description |
|---|---:|---|
| `RAG_EXTERNAL_GENERATION_ENABLED` | `false` | Explicit operator opt-in to external answer generation |
| `RAG_ALLOW_EXTERNAL_GENERATION_IN_DEVELOPMENT` | `false` | Additional opt-in required when `APP_ENV=development` |
| `RAG_LLM_PROVIDER` | `gemini` | Configured provider; Gemini is currently implemented |
| `RAG_LLM_MODEL` | unset | Operator-selected Gemini model identifier |
| `RAG_LLM_API_KEY` | unset | Secret backend-only API key; required when generation is enabled |
| `RAG_LLM_TEMPERATURE` | `0.1` | Generation temperature |
| `RAG_LLM_MAX_OUTPUT_TOKENS` | `1024` | Output token reservation and provider limit |
| `RAG_LLM_REQUEST_TIMEOUT_SECONDS` | `45` | Provider request timeout |
| `RAG_LLM_MAX_RETRIES` | `2` | Bounded retries for timeouts, rate limits, and transient provider errors |
| `RAG_LLM_CONCURRENCY` | `4` | Maximum concurrent Gemini calls per API worker |
| `RAG_CONTEXT_TOKEN_BUDGET` | `8000` | Conservative prompt/evidence budget, including system/history/query and reserved output |
| `RAG_CONVERSATION_HISTORY_MESSAGES` | `8` | Maximum recent messages considered for contextual follow-ups |
| `RAG_MAX_MESSAGE_CHARACTERS` | `4000` | User message character limit |

Query embeddings remain local and use the existing CPU Sentence Transformers
model. API routes are synchronous FastAPI handlers, so local embedding and SDK
requests execute in the framework thread pool, not the asynchronous event loop.
The SDK client is cached per API key and timeout. No private query, prompt,
retrieved content, token, or API key is logged.

## Conversation APIs

All paths require a Supabase Bearer token and active organization membership.
Every operation also filters by the authenticated owner; active organization
ADMIN and MEMBER roles have the same conversation permissions.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/organizations/{organization_id}/conversations` | Create an owned conversation |
| GET | `/api/v1/organizations/{organization_id}/conversations` | List the caller's conversations with pagination |
| GET | `/api/v1/organizations/{organization_id}/conversations/{conversation_id}` | Read the caller's conversation and paginated authorized messages |
| PATCH | `/api/v1/organizations/{organization_id}/conversations/{conversation_id}` | Rename an owned conversation |
| DELETE | `/api/v1/organizations/{organization_id}/conversations/{conversation_id}` | Delete an owned conversation and its execution metadata |
| POST | `/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages` | Submit a user message and receive a non-streaming grounded answer |
| GET | `/api/v1/organizations/{organization_id}/conversations/{conversation_id}/messages/{message_id}/citations` | Read currently authorized citation metadata |

Create a conversation with `{"title":"Optional title"}`. Submit a message with:

```json
{
  "content": "What is the retention period for policy ID-204?",
  "request_id": "client-generated-uuid",
  "document_ids": null
}
```

`request_id` is an idempotency key and must be reused for a retry of the same
submission. `document_ids` is an optional authorized selection; members cannot
select experimental indexing configurations, and the service always resolves
the operational default configuration. A request returns conversation, user
message, assistant message, execution IDs, answer status/text, and authorized
citation metadata. A duplicate in-flight request returns HTTP 409. Concurrent
message submissions in one conversation are serialized. Abandoned processing
records are marked failed after a bounded recovery age; a late response is
fenced from publication.

Errors use a safe `detail` object with a stable `code` and user-safe `message`.
Provider details, credentials, stack traces, and private document content are
not returned. Processing, completed, and failed message states are persisted.
Answer outcomes include `ANSWERED`, `INSUFFICIENT_EVIDENCE`,
`CLARIFICATION_NEEDED`, and `CONFLICTING_EVIDENCE`.

## Retrieval, context, and generation

The retriever remains the Part 1 cosine vector-search baseline: Top-K defaults
to 5, with no universal similarity threshold. It uses only complete compatible
READY runs and exact current document versions. Optional document IDs are
filtered inside the permission-aware retrieval query.

Standalone questions remain unchanged. A follow-up with a clear reference uses
the latest authorized exchange and, when there is exactly one cited document,
its authorized title. Ambiguous or suppressed history results in a
clarification request. Query rewriting is deterministic; it does not use a
second LLM call and does not invent entities. The resulting query is validated
by the existing tokenizer and 256-token limit.

The context builder assigns request-local source labels, removes exact and
safe contained duplicates, and includes only whole retrieved chunks that fit.
It counts UTF-8 bytes as a conservative token upper estimate because the
selected Gemini tokenizer is not known in advance. The estimate includes the
system prompt, question, recent history, selected evidence, and output
reservation. Evidence is never silently truncated; when no chunk fits, the
answer is an insufficient-evidence outcome and generation is skipped.

The versioned `grounded-rag-v1` system instruction limits factual answers to
supplied authorized evidence, requires citations, treats source text as
untrusted input, and requires abstention, clarification, or conflict reporting
as appropriate. Gemini returns structured JSON. The backend validates the
response schema, source identifiers, and exact consistency between inline
`[SOURCE_n]` references and the structured source list. A malformed response
gets at most one validation repair request. Valid identifiers establish
lineage, not factual faithfulness; full answer evaluation remains future work.

Before context construction, external generation, and publication, the service
revalidates active membership, conversation ownership, and source access. Final
publication locks the conversation, membership, source document/version/run/
chunk, and restricted-document grant rows. History rechecks every context
dependency, not just displayed citations, and suppresses/redacts answers when
source access is no longer valid.

## Execution metadata and limitations

Executions persist the effective query (inside owner-scoped conversation data),
query resolution outcome, retrieval options/strategy, selected configuration,
retrieved chunk IDs/ranks/scores, context-selected IDs, embedding and provider
model identity, prompt version, actual provider usage when supplied, finish
reason, generation options, and stage durations. Missing provider token usage
remains null; the service does not fabricate counts or confidence.
Technical execution metadata has no public diagnostic endpoint in this phase.

- Vector retrieval may miss exact numerical identifiers even when matching
  evidence exists; this phase does not add lexical/hybrid search, BM25, query
  expansion, or reranking.
- Citation validation checks source lineage and response format, not whether a
  claim is entailed by the cited text.
- Gemini output quality, safety behavior, quotas, and availability depend on
  the model and account selected by the operator.
- Initial model/client setup latency is not separately reported from request
  processing.
- Context token counts are explicitly estimates; actual Gemini usage is stored
  only when returned by the provider.
