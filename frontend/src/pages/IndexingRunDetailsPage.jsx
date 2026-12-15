/* eslint-disable react-hooks/set-state-in-effect */
import {
  ArrowLeft,
  Check,
  Copy,
  Eye,
  FileText,
  RefreshCw,
  Workflow,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  cancelIndexingRun,
  getIndexedChunk,
  getIndexingRun,
  listIndexedChunks,
  listIndexedPages,
  retryIndexingRun,
} from '../api/indexing'
import { resolveRunDocuments } from '../api/indexingDocuments'
import { previewDocumentPdf } from '../api/documents'
import IndexingRequestDialog from '../components/IndexingRequestDialog'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Modal,
  Skeleton,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'
import {
  formatDate,
  formatDuration,
  runStatusVariant,
  stageLabel,
  versionLabel,
} from './indexingFormat'

const STAGES = [
  'VALIDATING',
  'DOWNLOADING',
  'EXTRACTING',
  'PREPROCESSING',
  'CHUNKING',
  'EMBEDDING',
  'PERSISTING',
  'COMPLETED',
]
const PAGE_SIZE = 10

function isActive(run) {
  return run && (
    ['PENDING', 'PROCESSING'].includes(run.status) ||
    ['QUEUED', 'RUNNING'].includes(run.job?.status)
  )
}

function Stat({ label, value }) {
  return <div className="indexing-detail-stat"><span>{label}</span><strong>{value ?? '—'}</strong></div>
}

function PdfPreview({ open, onClose, organizationId, documentId, versionId, filename, pageNumber }) {
  const [url, setUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const requestId = useRef(0)

  useEffect(() => {
    if (!open || !organizationId || !documentId || !versionId) return undefined
    const request = ++requestId.current
    let active = true
    setLoading(true)
    setError(null)
    previewDocumentPdf(organizationId, documentId, versionId)
      .then(({ blob }) => {
        if (!active || request !== requestId.current) return
        setUrl(URL.createObjectURL(blob))
      })
      .catch((loadError) => {
        if (active && request === requestId.current) setError(loadError)
      })
      .finally(() => {
        if (active && request === requestId.current) setLoading(false)
      })
    return () => {
      active = false
      requestId.current += 1
    }
  }, [documentId, open, organizationId, versionId])

  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url)
  }, [url])

  return (
    <Modal
      className="pdf-preview-modal"
      description={`Original PDF · page ${pageNumber ?? 1}. No text highlight is inferred from cleaned-text offsets.`}
      onClose={() => { if (url) URL.revokeObjectURL(url); setUrl(''); onClose() }}
      open={open}
      title={`Original PDF · ${filename || 'Document'}`}
    >
      {loading ? <Skeleton height="65vh" /> : null}
      {error ? <ErrorState title="Original PDF unavailable" message={error.message} /> : null}
      {url ? (
        <iframe
          className="pdf-preview-frame"
          src={`${url}#page=${pageNumber || 1}`}
          title={`Original PDF page ${pageNumber || 1}`}
        />
      ) : null}
    </Modal>
  )
}

export default function IndexingRunDetailsPage() {
  const { runId } = useParams()
  const { activeOrganization } = useWorkspace()
  const organizationId = activeOrganization?.id
  const notify = useToast()
  const [run, setRun] = useState(null)
  const [documentMap, setDocumentMap] = useState(new Map())
  const [loadedScope, setLoadedScope] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState(null)
  const [tab, setTab] = useState('pages')
  const [pageData, setPageData] = useState(null)
  const [chunkData, setChunkData] = useState(null)
  const [pageNumber, setPageNumber] = useState(1)
  const [chunkPage, setChunkPage] = useState(1)
  const [textMode, setTextMode] = useState('cleaned')
  const [expandedChunk, setExpandedChunk] = useState('')
  const [selectedChunk, setSelectedChunk] = useState(null)
  const [previewPage, setPreviewPage] = useState(null)
  const [action, setAction] = useState('')
  const [acting, setActing] = useState(false)
  const [requestOpen, setRequestOpen] = useState(false)
  const requestId = useRef(0)
  const inFlight = useRef(false)
  const loadedScopeRef = useRef('')
  const documentMapRef = useRef(new Map())
  const scope = organizationId && runId ? `${organizationId}:${runId}` : ''

  const refresh = useCallback(async () => {
    if (!organizationId || !runId || inFlight.current) return
    inFlight.current = true
    const request = ++requestId.current
    const currentScope = `${organizationId}:${runId}`
    if (loadedScopeRef.current !== currentScope) setLoading(true)
    else setRefreshing(true)
    setError(null)
    try {
      const nextRun = await getIndexingRun(organizationId, runId)
      const nextDocuments = await resolveRunDocuments(
        organizationId,
        [nextRun],
        documentMapRef.current,
      )
      if (request !== requestId.current || currentScope !== scope) return
      setRun(nextRun)
      setDocumentMap(nextDocuments)
      documentMapRef.current = nextDocuments
      setLoadedScope(currentScope)
      loadedScopeRef.current = currentScope
    } catch (loadError) {
      if (request === requestId.current && currentScope === scope) setError(loadError)
    } finally {
      if (request === requestId.current) {
        inFlight.current = false
        setLoading(false)
        setRefreshing(false)
      }
    }
  }, [organizationId, runId, scope])

  useEffect(() => {
    setRun(null)
    setDocumentMap(new Map())
    documentMapRef.current = new Map()
    setLoadedScope('')
    loadedScopeRef.current = ''
    setPageData(null)
    setChunkData(null)
    setError(null)
    setPageNumber(1)
    setChunkPage(1)
    setExpandedChunk('')
    setSelectedChunk(null)
    setPreviewPage(null)
    setAction('')
    setRequestOpen(false)
    inFlight.current = false
  }, [organizationId, runId])

  useEffect(() => {
    void refresh()
    return () => {
      requestId.current += 1
      inFlight.current = false
    }
  }, [refresh])

  const active = isActive(run)
  useEffect(() => {
    if (!active || loadedScope !== scope) return undefined
    const timer = window.setInterval(() => void refresh(), 4000)
    return () => window.clearInterval(timer)
  }, [active, loadedScope, refresh, scope])

  useEffect(() => {
    if (
      loadedScope !== scope ||
      !run ||
      (active && run.current_stage !== 'PERSISTING') ||
      tab !== 'pages'
    ) return undefined
    let current = true
    listIndexedPages(organizationId, runId, pageNumber, PAGE_SIZE)
      .then((result) => { if (current) setPageData(result) })
      .catch((loadError) => { if (current) notify(loadError.message, 'error') })
    return () => { current = false }
  }, [active, loadedScope, notify, organizationId, pageNumber, run, runId, scope, tab])

  useEffect(() => {
    if (
      loadedScope !== scope ||
      !run ||
      (active && run.current_stage !== 'PERSISTING') ||
      tab !== 'chunks'
    ) return undefined
    let current = true
    listIndexedChunks(organizationId, runId, chunkPage, PAGE_SIZE)
      .then((result) => { if (current) setChunkData(result) })
      .catch((loadError) => { if (current) notify(loadError.message, 'error') })
    return () => { current = false }
  }, [active, chunkPage, loadedScope, notify, organizationId, run, runId, scope, tab])

  async function retry() {
    setActing(true)
    try {
      await retryIndexingRun(organizationId, runId)
      notify('Retry accepted and queued.')
      setAction('')
      await refresh()
    } catch (actionError) {
      notify(actionError.message, 'error')
    } finally {
      setActing(false)
    }
  }

  async function cancel() {
    setActing(true)
    try {
      await cancelIndexingRun(organizationId, runId)
      notify('Queued job cancelled.')
      setAction('')
      await refresh()
    } catch (actionError) {
      notify(actionError.message, 'error')
    } finally {
      setActing(false)
    }
  }

  async function inspectChunk(chunk) {
    setExpandedChunk((current) => current === chunk.id ? '' : chunk.id)
    if (selectedChunk?.id === chunk.id) return
    try {
      setSelectedChunk(await getIndexedChunk(organizationId, runId, chunk.id))
    } catch (chunkError) {
      notify(chunkError.message, 'error')
    }
  }

  async function copyContent(content) {
    try {
      await navigator.clipboard.writeText(content)
      notify('Chunk content copied.')
    } catch {
      notify('Clipboard access is unavailable in this browser context.', 'error')
    }
  }

  const currentRun = loadedScope === scope ? run : null
  const match = currentRun ? documentMap.get(currentRun.document_version_id) : null
  const snapshot = currentRun?.configuration_snapshot || {}
  const canInspectPersistedData =
    !active || currentRun?.current_stage === 'PERSISTING'

  return (
    <div className="page-stack indexing-page">
      <section className="page-heading">
        <div>
          <Link className="text-link indexing-back-link" to="/indexing/runs"><ArrowLeft size={14} /> All runs</Link>
          <span className="eyebrow">Run inspection</span>
          <h2>{match?.document.title || 'Indexing run'}</h2>
          <p>
            {match ? `${versionLabel(match.version)} · ${match.version.original_filename}` : currentRun?.document_version_id || 'Loading run details'}
          </p>
        </div>
        <div className="page-heading-actions">
          <Button disabled={loading} loading={refreshing} onClick={() => void refresh()} variant="secondary"><RefreshCw size={15} /> Refresh</Button>
          {currentRun?.status === 'FAILED' ? <Button onClick={() => setAction('retry')} variant="secondary">Retry run</Button> : null}
          {currentRun?.job?.status === 'QUEUED' ? <Button onClick={() => setAction('cancel')} variant="danger">Cancel queued job</Button> : null}
          {match && match.document.lifecycle_status === 'ACTIVE' ? <Button onClick={() => setRequestOpen(true)}>Reindex version</Button> : null}
        </div>
      </section>

      {loading && !currentRun ? (
        <div className="indexing-skeleton-list"><Skeleton height="130px" /><Skeleton height="280px" /></div>
      ) : error && !currentRun ? (
        <ErrorState title="Indexing run unavailable" message={error.message} onRetry={() => void refresh()} />
      ) : currentRun ? (
        <>
          {currentRun.error_message ? (
            <ErrorState title={currentRun.error_code || 'Indexing failed'} message={currentRun.error_message} />
          ) : null}
          <Card className="indexing-run-hero">
            <div className="indexing-run-hero-heading">
              <div><Badge variant={runStatusVariant(currentRun.status)}>{currentRun.status}</Badge><Badge variant={runStatusVariant(currentRun.job?.status)}>{currentRun.job?.status || 'No job'}</Badge></div>
              <span>Stage: <strong>{stageLabel(currentRun.current_stage)}</strong></span>
            </div>
            <div className="indexing-detail-stats">
              <Stat label="Pages extracted" value={`${currentRun.extracted_pages} / ${currentRun.total_pages}`} />
              <Stat
                label="Chunks"
                value={currentRun.status === 'READY'
                  ? currentRun.total_chunks.toLocaleString()
                  : canInspectPersistedData && chunkData
                    ? chunkData.total.toLocaleString()
                    : 'Pending'}
              />
              <Stat label="Embeddings" value={currentRun.status === 'READY' ? currentRun.total_embeddings.toLocaleString() : 'Pending publication'} />
              <Stat label="Tokens" value={currentRun.total_tokens.toLocaleString()} />
              <Stat label="Attempts" value={`${currentRun.job?.attempt_count ?? 0} / ${currentRun.job?.max_attempts ?? 0}`} />
              <Stat label="Total duration" value={formatDuration(currentRun.total_duration_ms)} />
            </div>
            {active ? <div aria-label={`Current stage ${stageLabel(currentRun.current_stage)}`} className="indexing-progress-track"><span className="indexing-progress-indeterminate" /></div> : null}
          </Card>

          <div className="indexing-run-columns">
            <Card className="indexing-card">
              <header className="indexing-card-heading"><div><h3>Run and job</h3><p>Identifiers and persisted lifecycle timestamps.</p></div></header>
              <dl className="indexing-detail-list">
                <div><dt>Run ID</dt><dd className="indexing-mono">{currentRun.id}</dd></div>
                <div><dt>Job ID</dt><dd className="indexing-mono">{currentRun.job?.id || '—'}</dd></div>
                <div><dt>Document version ID</dt><dd className="indexing-mono">{currentRun.document_version_id}</dd></div>
                <div><dt>Created</dt><dd>{formatDate(currentRun.created_at)}</dd></div>
                <div><dt>Started</dt><dd>{formatDate(currentRun.started_at)}</dd></div>
                <div><dt>Completed</dt><dd>{formatDate(currentRun.completed_at)}</dd></div>
                <div><dt>Next available</dt><dd>{formatDate(currentRun.job?.available_at)}</dd></div>
                <div><dt>Job last updated</dt><dd>{formatDate(currentRun.job?.updated_at)}</dd></div>
                <div><dt>Last job error</dt><dd>{currentRun.job?.last_error || '—'}</dd></div>
              </dl>
            </Card>
            <Card className="indexing-card">
              <header className="indexing-card-heading"><div><h3>Immutable configuration snapshot</h3><p>Settings recorded when this run was created.</p></div></header>
              <dl className="indexing-detail-list">
                <div><dt>Name</dt><dd>{snapshot.name || '—'}</dd></div>
                <div><dt>Marked default when queued</dt><dd>{snapshot.is_default ? 'Yes' : 'No'} · not a statement of the current default</dd></div>
                <div><dt>Strategy</dt><dd>{snapshot.chunking_strategy || '—'}</dd></div>
                <div><dt>Chunk size / overlap</dt><dd>{snapshot.chunk_size ?? '—'} / {snapshot.chunk_overlap ?? '—'} tokens</dd></div>
                <div><dt>Model</dt><dd>{snapshot.embedding_model || '—'}</dd></div>
                <div><dt>Dimensions</dt><dd>{snapshot.embedding_dimensions ?? '—'}</dd></div>
                <div><dt>Model / tokenizer revision</dt><dd>{snapshot.model_revision || '—'} / {snapshot.tokenizer_revision || '—'}</dd></div>
                <div><dt>Sequence limit</dt><dd>{snapshot.max_sequence_tokens ?? '—'} tokens including special tokens</dd></div>
                <div><dt>Preprocessing</dt><dd>{snapshot.preprocessing_version || '—'}</dd></div>
              </dl>
            </Card>
          </div>

          <Card className="indexing-card">
            <header className="indexing-card-heading"><div><h3>Processing stages</h3><p>The API returns the current stage and stage durations; individual stage timestamps are not available.</p></div></header>
            <div className="indexing-stage-list">
              {STAGES.map((stage) => {
                const stageIndex = STAGES.indexOf(currentRun.current_stage)
                const complete = currentRun.status === 'READY' || (stageIndex >= 0 && STAGES.indexOf(stage) < stageIndex)
                const current = currentRun.current_stage === stage
                return (
                  <div className={`indexing-stage ${complete ? 'stage-complete' : ''} ${current ? 'stage-current' : ''}`} key={stage}>
                    <span>{complete ? <Check size={14} /> : current ? <ActivityIcon /> : <span>{STAGES.indexOf(stage) + 1}</span>}</span>
                    <strong>{stageLabel(stage)}</strong>
                    {current ? <Badge variant={runStatusVariant(currentRun.status)}>{currentRun.status}</Badge> : null}
                  </div>
                )
              })}
            </div>
            <div className="indexing-duration-grid">
              {[
                ['Download', currentRun.download_duration_ms],
                ['Extraction', currentRun.extraction_duration_ms],
                ['Preprocessing', currentRun.preprocessing_duration_ms],
                ['Chunking', currentRun.chunking_duration_ms],
                ['Embedding', currentRun.embedding_duration_ms],
                ['Total', currentRun.total_duration_ms],
              ].map(([label, duration]) => <Stat key={label} label={`${label} duration`} value={formatDuration(duration)} />)}
            </div>
          </Card>

          <Card className="indexing-card">
            <div className="tab-list" role="tablist">
              {['pages', 'chunks'].map((name) => (
                <button aria-selected={tab === name} className={`tab-button ${tab === name ? 'active' : ''}`} key={name} onClick={() => setTab(name)} role="tab" type="button">{name === 'pages' ? 'Extracted pages' : 'Chunks'}</button>
              ))}
            </div>
            {tab === 'pages' ? (
              <>
                {!canInspectPersistedData ? <EmptyState icon={FileText} title="Page inspection is not available yet" message="Page records become available during persistence, after local embedding generation. The run stage and counters above reflect persisted backend progress." /> : pageData?.items.length ? (
                  <div className="indexing-inspection-list">
                    {pageData.items.map((pageItem) => (
                      <article className="indexing-page-item" key={pageItem.id}>
                        <header>
                          <div>
                            <h4>Page {pageItem.page_number}</h4>
                            <Badge variant={pageItem.extraction_status === 'EXTRACTED' ? 'success' : 'warning'}>{pageItem.extraction_status}</Badge>
                            {pageItem.extraction_metadata?.scanned_or_image_only ? <Badge variant="neutral">Image-only · OCR unavailable</Badge> : null}
                          </div>
                          <span>{pageItem.character_count.toLocaleString()} chars · {pageItem.token_count.toLocaleString()} tokens</span>
                        </header>
                        <div className="indexing-page-controls">
                          <div className="tab-list" role="tablist" aria-label={`Text version for page ${pageItem.page_number}`}>
                            <button aria-selected={textMode === 'cleaned'} className={`tab-button ${textMode === 'cleaned' ? 'active' : ''}`} onClick={() => setTextMode('cleaned')} role="tab" type="button">Cleaned text</button>
                            <button aria-selected={textMode === 'raw'} className={`tab-button ${textMode === 'raw' ? 'active' : ''}`} onClick={() => setTextMode('raw')} role="tab" type="button">Raw text</button>
                          </div>
                          {match ? <Button onClick={() => setPreviewPage(pageItem.page_number)} size="small" variant="secondary"><Eye size={14} /> Open original PDF page</Button> : null}
                        </div>
                        {!pageItem.raw_text?.trim() && !pageItem.cleaned_text?.trim() ? <p className="indexing-empty-page">No extractable text on this page. {pageItem.extraction_metadata?.scanned_or_image_only ? 'This page appears image-only; OCR is not supported.' : 'The page is empty or contains no selectable text.'}</p> : null}
                        <pre className="indexing-text-preview">{textMode === 'raw' ? pageItem.raw_text : pageItem.cleaned_text}</pre>
                      </article>
                    ))}
                  </div>
                ) : <EmptyState icon={FileText} title={active ? 'Page records are being persisted' : 'No page records'} message={active ? 'Page records will appear here as database batches are committed.' : 'This run did not persist extracted page records.'} />}
                {canInspectPersistedData && pageData?.pages > 1 ? <Pager page={pageNumber} pages={pageData.pages} onPage={setPageNumber} total={pageData.total} /> : null}
              </>
            ) : (
              <>
                {!canInspectPersistedData ? <EmptyState icon={Workflow} title="Chunks are being prepared" message="Chunk records become available during persistence, after local embedding generation. No progress is simulated." /> : chunkData?.items.length ? (
                  <div className="indexing-inspection-list">
                    {chunkData.items.map((chunk) => {
                      const expanded = expandedChunk === chunk.id
                      const detail = selectedChunk?.id === chunk.id ? selectedChunk : chunk
                      return (
                        <article className="indexing-chunk-item" key={chunk.id}>
                          <header>
                            <div><h4>Chunk {chunk.chunk_index}</h4><Badge variant={chunk.embedding_available ? 'success' : 'neutral'}>{chunk.embedding_available ? 'Embedding available' : 'No embedding'}</Badge></div>
                            <span>{chunk.token_count} tokens · {chunk.character_count} chars · pages {chunk.page_start}–{chunk.page_end}</span>
                          </header>
                          <div className="indexing-chunk-content">
                            <pre className={expanded ? 'expanded' : ''}>{chunk.content}</pre>
                          </div>
                          <div className="indexing-chunk-actions">
                            <Button onClick={() => void inspectChunk(chunk)} size="small" variant="secondary">{expanded ? 'Hide details' : 'Details and source spans'}</Button>
                            <Button onClick={() => void copyContent(chunk.content)} size="small" variant="ghost"><Copy size={14} /> Copy content</Button>
                            {match ? <Button onClick={() => setPreviewPage(chunk.page_start)} size="small" variant="ghost"><Eye size={14} /> Source PDF page</Button> : null}
                          </div>
                          {expanded ? (
                            <div className="indexing-source-details">
                              <strong>Source spans · cleaned-text character offsets</strong>
                              <p>These offsets refer to cleaned page text, not PDF coordinates. No PDF text highlighting is inferred.</p>
                              <pre>{JSON.stringify(detail.source_spans, null, 2)}</pre>
                              <dl className="indexing-detail-list">
                                <div><dt>Strategy</dt><dd>{snapshot.chunking_strategy || '—'}</dd></div>
                                <div><dt>Configuration</dt><dd>{snapshot.name || currentRun.configuration_id}</dd></div>
                                <div><dt>Content hash</dt><dd className="indexing-mono">{detail.content_hash}</dd></div>
                                <div><dt>Embedding available</dt><dd>{detail.embedding_available ? 'Yes' : 'No'}</dd></div>
                              </dl>
                            </div>
                          ) : null}
                        </article>
                      )
                    })}
                  </div>
                ) : <EmptyState icon={Workflow} title={active ? 'Chunk records are being persisted' : 'No chunks available'} message={active ? 'Chunks and embeddings will appear here as persistence batches are committed.' : 'No chunk records were persisted for this run.'} />}
                {canInspectPersistedData && chunkData?.pages > 1 ? <Pager page={chunkPage} pages={chunkData.pages} onPage={setChunkPage} total={chunkData.total} /> : null}
              </>
            )}
          </Card>
        </>
      ) : null}

      <IndexingRequestDialog
        initialVersionIds={match ? [match.version.id] : []}
        onAccepted={(result) => {
          notify(result.reused?.length ? 'Matching indexing run reused.' : 'Reindex accepted and queued.')
          void refresh()
        }}
        onClose={() => setRequestOpen(false)}
        open={requestOpen}
        organizationId={organizationId}
        title="Reindex this exact version"
        versionOptions={match ? [{
          ...match.version,
          document_id: match.document.id,
          title: match.document.title,
        }] : []}
      />

      <PdfPreview
        documentId={match?.document.id}
        filename={match?.version.original_filename}
        onClose={() => setPreviewPage(null)}
        open={Boolean(previewPage && match)}
        organizationId={organizationId}
        pageNumber={previewPage}
        versionId={match?.version.id}
      />

      <Modal
        open={Boolean(action)}
        title={action === 'retry' ? 'Retry indexing run?' : 'Cancel queued job?'}
        description={action === 'retry'
          ? 'The job will use the immutable configuration snapshot and remaining attempt limit.'
          : 'Only queued jobs can be cancelled. A running job cannot be stopped through this endpoint.'}
        onClose={() => setAction('')}
        footer={
          <>
            <Button onClick={() => setAction('')} variant="secondary">Keep run</Button>
            <Button loading={acting} onClick={() => void (action === 'retry' ? retry() : cancel())} variant={action === 'cancel' ? 'danger' : 'primary'}>
              {action === 'retry' ? 'Retry run' : 'Cancel job'}
            </Button>
          </>
        }
      >
        <p className="indexing-mono">{runId}</p>
      </Modal>
    </div>
  )
}

function ActivityIcon() {
  return <span className="indexing-stage-spinner" aria-hidden="true" />
}

function Pager({ page, pages, total, onPage }) {
  return (
    <div className="pagination">
      <span>{total} records</span>
      <div>
        <button aria-label="Previous page" className="icon-button" disabled={page <= 1} onClick={() => onPage((value) => Math.max(1, value - 1))} type="button"><ArrowLeft size={15} /></button>
        <span>Page {page} of {pages}</span>
        <button aria-label="Next page" className="icon-button" disabled={page >= pages} onClick={() => onPage((value) => value + 1)} type="button"><ArrowLeft className="pager-next-icon" size={15} /></button>
      </div>
    </div>
  )
}
