/* eslint-disable react-hooks/set-state-in-effect */
import {
  AlertTriangle,
  Clock3,
  Database,
  Eye,
  Search,
  SlidersHorizontal,
} from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { listAllActiveDocuments } from '../api/documents'
import { listIndexingConfigurations } from '../api/indexing'
import { inspectSemanticRetrieval } from '../api/retrieval'
import DocumentSourcePreview from '../assistant/DocumentSourcePreview'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Select,
  Skeleton,
} from '../components/ui'
import { useWorkspace } from '../workspace/useWorkspace'

const MAX_QUERY_CHARACTERS = 4000

function friendlyError(error) {
  if (error?.status === 401) return 'Your session expired. Sign in again to continue.'
  if (error?.status === 403) return 'Retrieval inspection requires an active organization administrator membership.'
  if (error?.status === 404) return 'The selected configuration or document is no longer available.'
  if (error?.status === 409) return 'The organization’s default indexing configuration is unavailable or changed.'
  if (error?.status === 422) return 'Check the query and retrieval options. Queries are limited by the embedding model’s token limit.'
  if (error?.status === 503) return 'The retrieval service is temporarily unavailable.'
  return error?.message || 'The retrieval request could not be completed.'
}

function durationLabel(value) {
  if (value === null || value === undefined) return '—'
  return `${value.toLocaleString()} ms`
}

function DocumentSelector({
  documents,
  loading,
  selectedIds,
  onChange,
}) {
  const [search, setSearch] = useState('')
  const visible = documents.filter((document) =>
    document.title.toLowerCase().includes(search.trim().toLowerCase()),
  )

  return (
    <div className="retrieval-document-selector">
      <label className="retrieval-field-label">Optional document selection</label>
      <Input
        aria-label="Search authorized documents"
        onChange={(event) => setSearch(event.target.value)}
        placeholder="Search authorized documents"
        value={search}
      />
      {selectedIds.length ? (
        <button
          className="retrieval-reset-selection"
          onClick={() => onChange([])}
          type="button"
        >
          Clear selection and search all accessible documents
        </button>
      ) : (
        <small>All accessible documents are included unless you select specific documents.</small>
      )}
      <div className="retrieval-document-list">
        {loading ? (
          <Skeleton height="42px" />
        ) : visible.length ? (
          visible.map((document) => {
            const version = document.current_version
            const ready = version?.processing_status === 'READY'
            return (
              <label
                className={`retrieval-document-option${ready ? '' : ' retrieval-document-option-disabled'}`}
                key={document.id}
              >
                <input
                  checked={selectedIds.includes(document.id)}
                  disabled={!ready || (!selectedIds.includes(document.id) && selectedIds.length >= 100)}
                  onChange={(event) => {
                    onChange(
                      event.target.checked
                        ? [...selectedIds, document.id]
                        : selectedIds.filter((id) => id !== document.id),
                    )
                  }}
                  type="checkbox"
                />
                <span>
                  <strong>{document.title}</strong>
                  <small>
                    {ready
                      ? `Version ${version.version_number} · ready`
                      : `Version ${version?.version_number ?? '—'} · ${version?.processing_status?.toLowerCase() || 'unavailable'}`}
                  </small>
                </span>
                <Badge variant={ready ? 'success' : 'warning'}>
                  {ready ? 'Ready' : version?.processing_status || 'Unavailable'}
                </Badge>
              </label>
            )
          })
        ) : (
          <p className="retrieval-selector-empty">
            {documents.length
              ? 'No authorized documents match this search.'
              : 'No active authorized documents are available.'}
          </p>
        )}
      </div>
    </div>
  )
}

function RetrievalResultCard({ result, onOpenSource }) {
  return (
    <article className="retrieval-result-card">
      <header className="retrieval-result-header">
        <div className="retrieval-result-heading">
          <span className="retrieval-rank">#{result.rank}</span>
          <div>
            <h3>{result.document_title}</h3>
            <p>
              Version {result.version_number}
              {result.source_page_numbers?.length
                ? ` · page${result.source_page_numbers.length === 1 ? '' : 's'} ${result.source_page_numbers.join(', ')}`
                : ''}
            </p>
          </div>
        </div>
        <div className="retrieval-score">
          <span>Cosine similarity</span>
          <strong>{Number(result.cosine_similarity).toFixed(4)}</strong>
          <meter
            aria-label={`Cosine similarity ${Number(result.cosine_similarity).toFixed(4)}`}
            max="1"
            min="-1"
            value={result.cosine_similarity}
          />
        </div>
      </header>
      <div className="retrieval-chunk-content">{result.content}</div>
      <div className="retrieval-result-actions">
        <Button
          onClick={() => onOpenSource(result)}
          size="small"
          variant="secondary"
        >
          <Eye aria-hidden="true" size={14} />
          Open source PDF
        </Button>
        <details className="retrieval-technical-details">
          <summary>Technical metadata</summary>
          <dl className="retrieval-metadata-grid">
            <div><dt>Cosine distance</dt><dd>{Number(result.cosine_distance).toFixed(6)}</dd></div>
            <div><dt>Chunk ID</dt><dd>{result.chunk_id}</dd></div>
            <div><dt>Indexing run</dt><dd>{result.indexing_run_id}</dd></div>
            <div><dt>Configuration</dt><dd>{result.configuration_id}</dd></div>
            <div><dt>Token / character count</dt><dd>{result.token_count} / {result.character_count}</dd></div>
            <div><dt>Embedding model</dt><dd>{result.embedding_model}</dd></div>
            <div><dt>Dimensions</dt><dd>{result.embedding_dimensions}</dd></div>
            <div><dt>Model revision</dt><dd>{result.model_revision}</dd></div>
            <div><dt>Tokenizer revision</dt><dd>{result.tokenizer_revision}</dd></div>
            <div><dt>Version ID</dt><dd>{result.document_version_id}</dd></div>
          </dl>
        </details>
      </div>
    </article>
  )
}

export default function RetrievalLabPage() {
  const { activeOrganization } = useWorkspace()
  const organizationId = activeOrganization?.id
  const organizationRef = useRef(organizationId)
  const requestId = useRef(0)
  const [configurations, setConfigurations] = useState([])
  const [documents, setDocuments] = useState([])
  const [loadedOrganizationId, setLoadedOrganizationId] = useState('')
  const [loadingOptions, setLoadingOptions] = useState(true)
  const [optionsError, setOptionsError] = useState(null)
  const [query, setQuery] = useState('')
  const [topK, setTopK] = useState('5')
  const [minimumSimilarity, setMinimumSimilarity] = useState('')
  const [searchMode, setSearchMode] = useState('EXACT')
  const [configurationId, setConfigurationId] = useState('')
  const [documentIds, setDocumentIds] = useState([])
  const [category, setCategory] = useState('')
  const [tagsText, setTagsText] = useState('')
  const [resultState, setResultState] = useState(null)
  const [resultError, setResultError] = useState(null)
  const [searching, setSearching] = useState(false)
  const [sourcePreview, setSourcePreview] = useState(null)

  useEffect(() => {
    organizationRef.current = organizationId
  }, [organizationId])

  useEffect(() => {
    if (!organizationId) return undefined
    const currentOrganizationId = organizationId
    let active = true
    requestId.current += 1
    setLoadingOptions(true)
    setOptionsError(null)
    setLoadedOrganizationId('')
    setConfigurations([])
    setDocuments([])
    setDocumentIds([])
    setConfigurationId('')
    setResultState(null)
    setResultError(null)
    setSearching(false)
    setSourcePreview(null)
    setQuery('')
    setTopK('5')
    setMinimumSimilarity('')
    setSearchMode('EXACT')
    setCategory('')
    setTagsText('')
    Promise.all([
      listIndexingConfigurations(currentOrganizationId),
      listAllActiveDocuments(currentOrganizationId),
    ])
      .then(([nextConfigurations, nextDocuments]) => {
        if (!active || organizationRef.current !== currentOrganizationId) return
        setConfigurations(nextConfigurations)
        setDocuments(nextDocuments)
        setConfigurationId(
          nextConfigurations.find((item) => item.is_default)?.id || '',
        )
        setLoadedOrganizationId(currentOrganizationId)
      })
      .catch((error) => {
        if (active && organizationRef.current === currentOrganizationId) {
          setOptionsError(error)
          setLoadedOrganizationId(currentOrganizationId)
        }
      })
      .finally(() => {
        if (active && organizationRef.current === currentOrganizationId) {
          setLoadingOptions(false)
        }
      })
    return () => {
      active = false
      requestId.current += 1
    }
  }, [organizationId])

  const scoped = loadedOrganizationId === organizationId
  const visibleConfigurations = scoped ? configurations : []
  const visibleDocuments = useMemo(
    () => (scoped ? documents : []),
    [documents, scoped],
  )
  const defaultConfiguration = visibleConfigurations.find(
    (configuration) => configuration.is_default,
  )
  const categories = useMemo(
    () =>
      [...new Set(visibleDocuments.map((document) => document.category).filter(Boolean))]
        .sort((left, right) => left.localeCompare(right)),
    [visibleDocuments],
  )
  const parsedTags = [
    ...new Set(
      tagsText
        .split(',')
        .map((tag) => tag.trim())
        .filter(Boolean),
    ),
  ]

  async function runInspection(event) {
    event.preventDefault()
    if (!organizationId || !query.trim() || query.length > MAX_QUERY_CHARACTERS || searching) return
    const currentOrganizationId = organizationId
    const request = ++requestId.current
    const metadataFilters = {
      ...(category ? { document_category: category } : {}),
      ...(parsedTags.length ? { document_tags: parsedTags } : {}),
    }
    const payload = {
      query: query.trim(),
      top_k: Number(topK),
      search_mode: searchMode,
      ...(minimumSimilarity !== ''
        ? { minimum_similarity: Number(minimumSimilarity) }
        : {}),
      ...(configurationId && configurationId !== defaultConfiguration?.id
        ? { configuration_id: configurationId }
        : {}),
      ...(documentIds.length ? { document_ids: documentIds } : {}),
      ...(Object.keys(metadataFilters).length
        ? { metadata_filters: metadataFilters }
        : {}),
    }
    setSearching(true)
    setResultError(null)
    setResultState(null)
    try {
      const result = await inspectSemanticRetrieval(
        currentOrganizationId,
        payload,
      )
      if (
        request !== requestId.current ||
        organizationRef.current !== currentOrganizationId
      ) return
      setResultState({ organizationId: currentOrganizationId, result })
    } catch (error) {
      if (
        request === requestId.current &&
        organizationRef.current === currentOrganizationId
      ) setResultError(error)
    } finally {
      if (request === requestId.current) setSearching(false)
    }
  }

  const result =
    resultState?.organizationId === organizationId
      ? resultState.result
      : null
  const tagValidation =
    parsedTags.length > 10
      ? 'A maximum of 10 tags is supported.'
      : parsedTags.some((tag) => tag.length > 50)
        ? 'Each tag must be 50 characters or fewer.'
        : ''
  const queryTooLong = query.length > MAX_QUERY_CHARACTERS
  const invalidTopK =
    !Number.isInteger(Number(topK)) || Number(topK) < 1 || Number(topK) > 20
  const invalidSimilarity =
    minimumSimilarity !== '' &&
    (!Number.isFinite(Number(minimumSimilarity)) ||
      Number(minimumSimilarity) < -1 ||
      Number(minimumSimilarity) > 1)

  return (
    <div className="page-stack retrieval-lab-page">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Knowledge operations</span>
          <h2>Retrieval Lab</h2>
          <p>Inspect authorized vector search results for this organization.</p>
        </div>
      </section>

      <Card className="retrieval-explanation">
        <SlidersHorizontal aria-hidden="true" size={18} />
        <p>
          Exact search is exhaustive cosine vector similarity search; it does
          not mean exact keyword matching. Results are restricted to documents
          you are authorized to access and the selected configuration.
        </p>
      </Card>

      {loadingOptions && !scoped ? (
        <Card className="retrieval-options-loading">
          <Skeleton height="44px" />
          <Skeleton height="44px" />
          <Skeleton height="44px" />
        </Card>
      ) : optionsError ? (
        <ErrorState
          message={friendlyError(optionsError)}
          title="Retrieval options unavailable"
        />
      ) : (
        <Card className="retrieval-controls-card">
          <form className="retrieval-controls" onSubmit={(event) => void runInspection(event)}>
            <label className="field retrieval-query-field">
              <span>Retrieval query</span>
              <textarea
                className="text-input retrieval-query-input"
                maxLength={MAX_QUERY_CHARACTERS}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Ask a question to inspect matching evidence…"
                required
                rows={3}
                value={query}
              />
              <small>{query.length.toLocaleString()} / {MAX_QUERY_CHARACTERS.toLocaleString()} characters · token limit is enforced by the backend</small>
            </label>

            <div className="retrieval-control-grid">
              <Input
                label="Top-K"
                max={20}
                min={1}
                onChange={(event) => setTopK(event.target.value)}
                type="number"
                value={topK}
              />
              <Input
                label="Minimum cosine similarity (optional)"
                max={1}
                min={-1}
                onChange={(event) => setMinimumSimilarity(event.target.value)}
                placeholder="No threshold"
                step={0.01}
                type="number"
                value={minimumSimilarity}
              />
              <Select
                label="Vector search mode"
                onChange={(event) => setSearchMode(event.target.value)}
                value={searchMode}
              >
                <option value="EXACT">Exact · exhaustive</option>
                <option value="APPROXIMATE">Approximate · HNSW</option>
              </Select>
              <Select
                label="Indexing configuration"
                onChange={(event) => setConfigurationId(event.target.value)}
                value={configurationId}
              >
                {visibleConfigurations.map((configuration) => (
                  <option key={configuration.id} value={configuration.id}>
                    {configuration.name}{configuration.is_default ? ' · operational default' : ''}
                  </option>
                ))}
              </Select>
            </div>

            <div className="retrieval-filter-grid">
              <Select
                label="Document category"
                onChange={(event) => setCategory(event.target.value)}
                value={category}
              >
                <option value="">All categories</option>
                {categories.map((item) => <option key={item} value={item}>{item}</option>)}
              </Select>
              <Input
                error={tagValidation}
                hint="Comma-separated; up to 10 tags."
                label="Document tags"
                maxLength={600}
                onChange={(event) => setTagsText(event.target.value)}
                placeholder="e.g. policy, onboarding"
                value={tagsText}
              />
            </div>

            <DocumentSelector
              documents={visibleDocuments}
              loading={loadingOptions && !scoped}
              onChange={setDocumentIds}
              selectedIds={documentIds}
            />

            {visibleConfigurations.length && !defaultConfiguration ? (
              <ErrorState
                message="Set an operational default indexing configuration before running retrieval."
                title="Default configuration missing"
              />
            ) : null}
            <div className="retrieval-submit-row">
              <span>Top-K is limited to 20. No similarity threshold is applied unless you set one.</span>
              <Button
                disabled={
                  !query.trim() ||
                  queryTooLong ||
                  invalidTopK ||
                  invalidSimilarity ||
                  Boolean(tagValidation) ||
                  !defaultConfiguration ||
                  searching
                }
                loading={searching}
                type="submit"
              >
                <Search aria-hidden="true" size={15} />
                Inspect retrieval
              </Button>
            </div>
          </form>
        </Card>
      )}

      {resultError ? (
        <ErrorState
          message={friendlyError(resultError)}
          onRetry={() => {
            const form = document.querySelector('.retrieval-controls')
            form?.requestSubmit()
          }}
          title="Retrieval request failed"
        />
      ) : null}

      {result ? (
        <section aria-live="polite" className="retrieval-results">
          <header className="retrieval-results-heading">
            <div>
              <span className="eyebrow">Inspection results</span>
              <h3>Authorized matching chunks</h3>
            </div>
            <Badge variant={result.diagnostics.exhaustive ? 'success' : 'warning'}>
              {result.diagnostics.exhaustive ? 'Exhaustive search' : 'Approximate search'}
            </Badge>
          </header>

          {result.diagnostics.approximate_filtering_may_underfill ? (
            <Card className="retrieval-warning">
              <AlertTriangle aria-hidden="true" size={17} />
              <p>
                Approximate vector search with authorization and metadata
                filtering may return fewer than Top-K results. This result is
                not guaranteed to be exhaustive.
              </p>
            </Card>
          ) : null}

          <div className="retrieval-metrics-grid">
            <div className="retrieval-metric"><span>Results</span><strong>{result.result_count}</strong></div>
            <div className="retrieval-metric"><span>Query tokens</span><strong>{result.query_token_count}</strong><small>{result.query_input_token_count} input tokens</small></div>
            <div className="retrieval-metric"><span>Configuration</span><strong>{result.effective_options.configuration_name}</strong></div>
            <div className="retrieval-metric"><span><Clock3 size={13} /> Query processing</span><strong>{durationLabel(result.query_processing_duration_ms)}</strong></div>
            <div className="retrieval-metric"><span><Clock3 size={13} /> Query embedding</span><strong>{durationLabel(result.query_embedding_duration_ms)}</strong></div>
            <div className="retrieval-metric"><span><Database size={13} /> Database retrieval</span><strong>{durationLabel(result.database_retrieval_duration_ms)}</strong></div>
            <div className="retrieval-metric"><span><Clock3 size={13} /> Total</span><strong>{durationLabel(result.total_duration_ms)}</strong></div>
          </div>
          <p className="retrieval-timing-note">
            Stage durations are reported independently by the backend; do not
            add them as if they were mutually exclusive.
          </p>

          <details className="retrieval-effective-options">
            <summary>Effective retrieval options and diagnostics</summary>
            <dl className="retrieval-metadata-grid">
              <div><dt>Top-K</dt><dd>{result.effective_options.top_k}</dd></div>
              <div><dt>Minimum similarity</dt><dd>{result.effective_options.minimum_similarity ?? 'None'}</dd></div>
              <div><dt>Search mode</dt><dd>{result.effective_options.search_mode}</dd></div>
              <div><dt>Exhaustive</dt><dd>{result.diagnostics.exhaustive ? 'Yes' : 'No'}</dd></div>
              <div><dt>Approximate filtering may underfill</dt><dd>{result.diagnostics.approximate_filtering_may_underfill ? 'Yes' : 'No'}</dd></div>
              <div><dt>Selected documents</dt><dd>{result.effective_options.document_ids?.length || 'All authorized'}</dd></div>
            </dl>
          </details>

          {result.results.length ? (
            <div className="retrieval-results-list">
              {result.results.map((item) => (
                <RetrievalResultCard
                  key={item.chunk_id}
                  onOpenSource={(source) =>
                    setSourcePreview({
                      ...source,
                      previewOrganizationId: organizationId,
                    })
                  }
                  result={item}
                />
              ))}
            </div>
          ) : (
            <EmptyState
              icon={Search}
              title="No authorized matching chunks"
              message={
                result.diagnostics.empty_reason === 'NO_COMPATIBLE_AUTHORIZED_CONTENT'
                  ? 'No compatible, successfully indexed content matched this query and scope.'
                  : 'Try a different query or adjust the retrieval filters.'
              }
            />
          )}
        </section>
      ) : null}

      <DocumentSourcePreview
        onClose={() => setSourcePreview(null)}
        organizationId={organizationId}
        source={
          sourcePreview?.previewOrganizationId === organizationId
            ? sourcePreview
            : null
        }
      />
    </div>
  )
}
