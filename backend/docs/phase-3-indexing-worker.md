# Phase 3 indexing worker

The indexing worker reads private PDFs from the configured Supabase Storage bucket,
extracts and chunks text locally, generates CPU embeddings, and persists the output
to PostgreSQL. PDF text is never sent to an embedding service. Model artifacts are
downloaded and cached locally from the configured Hugging Face model revisions.

## WSL2 installation

From `backend/`, activate the WSL virtual environment and install CPU-only PyTorch
before the project dependencies:

```bash
source ~/.venvs/infera/bin/activate
python -m pip install --upgrade pip
python -m pip install 'torch>=2.2,<3.0' --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[dev]'
```

The first worker run downloads `sentence-transformers/all-MiniLM-L6-v2` and its
tokenizer into `INDEXING_MODEL_CACHE_DIR`. The model is loaded lazily and cached for
the worker process. For strict experiment reproducibility, set both revision
variables to immutable Hugging Face commit identifiers instead of `main`.

Apply database changes from `backend/`:

```bash
python -m alembic upgrade head
```

Start the API and worker in separate WSL terminals:

```bash
cd /mnt/d/Infera/backend
source ~/.venvs/infera/bin/activate
python -m uvicorn app.main:app --reload
```

```bash
cd /mnt/d/Infera/backend
source ~/.venvs/infera/bin/activate
python -m app.modules.rag.indexing.worker
```

The worker processes one job at a time. `SIGINT` and `SIGTERM` stop new claims and
allow the active job to finish. If a process is terminated abruptly, another worker
reclaims its job after the lease expires.

## Worker settings

See `backend/.env.example` for the full list. Important settings:

| Setting | Default | Description |
|---|---:|---|
| `INDEXING_MODEL_REVISION` | `main` | Sentence Transformer model revision |
| `INDEXING_TOKENIZER_REVISION` | `main` | Tokenizer revision |
| `INDEXING_MODEL_CACHE_DIR` | `~/.cache/infera/models` | Local model cache |
| `INDEXING_DEVICE` | `cpu` | CPU is the only supported device |
| `INDEXING_BATCH_SIZE` | `32` | Embedding batch size |
| `INDEXING_MAX_SEQUENCE_TOKENS` | `256` | Full input limit including special tokens |
| `INDEXING_AUTO_ENABLED` | `true` | Enqueue default indexing after upload |
| `INDEXING_POLL_INTERVAL_SECONDS` | `2` | Idle queue poll interval |
| `INDEXING_HEARTBEAT_INTERVAL_SECONDS` | `15` | Worker lease renewal interval |
| `INDEXING_LEASE_TIMEOUT_SECONDS` | `90` | Abandoned-job lease timeout |
| `INDEXING_MAX_ATTEMPTS` | `3` | Maximum automatic attempts |
| `INDEXING_PERSIST_BATCH_SIZE` | `250` | Bounded page/chunk insert batch |

Set the cache path to an absolute WSL path in `.env`, for example
`/home/<linux-user>/.cache/infera/models`. Keep all existing credentials private.

## Organization administrator API

All endpoints require the existing Supabase Bearer token and active organization
ADMIN membership. Replace `{organization_id}` with the organization UUID.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/organizations/{organization_id}/indexing-runs` | Enqueue one document version |
| POST | `/api/v1/organizations/{organization_id}/indexing-runs/batch` | Enqueue up to 100 versions |
| GET | `/api/v1/organizations/{organization_id}/indexing-runs` | Paginated history; optional `status`, `document_version_id` |
| GET | `/api/v1/organizations/{organization_id}/indexing-runs/summary` | Run, job, and version status counts |
| GET | `/api/v1/organizations/{organization_id}/indexing-runs/{run_id}` | Run progress and job attempts |
| POST | `/api/v1/organizations/{organization_id}/indexing-runs/{run_id}/retry` | Retry a failed run within its attempt limit |
| POST | `/api/v1/organizations/{organization_id}/indexing-runs/{run_id}/cancel` | Cancel a queued run |
| GET | `/api/v1/organizations/{organization_id}/indexing-runs/{run_id}/pages` | Paginated raw and cleaned extracted text |
| GET | `/api/v1/organizations/{organization_id}/indexing-runs/{run_id}/chunks` | Paginated chunks and embedding availability |
| GET | `/api/v1/organizations/{organization_id}/indexing-runs/{run_id}/chunks/{chunk_id}` | One chunk, without its raw vector |

Enqueue one run with:

```json
{
  "document_version_id": "UUID",
  "configuration_id": "UUID or null"
}
```

Omit `configuration_id` to snapshot the current default configuration. To explicitly
reindex a successfully indexed version, submit another request; each successful
historical run and its vectors are retained. The batch body is
`{"document_version_ids":["UUID", "..."],"configuration_id":null}`. Creation returns
HTTP 202 with persisted run and nested job identifiers/statuses.

Configuration management remains under
`/api/v1/organizations/{organization_id}/indexing-configurations`. Supported chunk
strategies are `FIXED_SIZE` and `RECURSIVE`. The supported model is
`sentence-transformers/all-MiniLM-L6-v2` (384 dimensions); the configured full input
limit is 256 tokens including special tokens, normally allowing at most 254 content
tokens.

New uploads and replacement versions are enqueued transactionally when automatic
indexing is enabled. Version processing status is independent of lifecycle status.
Only a completed run compatible with the current default configuration sets that
version to `READY`; experimental run failures do not replace a prior compatible
successful index. Archiving cancels queued/running jobs and fences active workers.
Permanent document deletion cascades through runs, pages, chunks, embeddings, and
jobs after the existing storage cleanup succeeds.
