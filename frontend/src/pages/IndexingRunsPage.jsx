/* eslint-disable react-hooks/set-state-in-effect */
import {
  ChevronLeft,
  ChevronRight,
  Eye,
  RefreshCw,
  Search,
  Workflow,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { cancelIndexingRun, listIndexingRuns, retryIndexingRun } from '../api/indexing'
import { resolveRunDocuments } from '../api/indexingDocuments'
import IndexingRequestDialog from '../components/IndexingRequestDialog'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Modal,
  Select,
  Skeleton,
  Table,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'
import { formatDate, formatDuration, runStatusVariant, stageLabel } from './indexingFormat'

const PAGE_SIZE = 20
const QUERY_SIZE = 100
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i

async function loadRuns(organizationId, status, versionId, knownDocuments) {
  const first = await listIndexingRuns(organizationId, {
    page: 1,
    page_size: QUERY_SIZE,
    status,
    document_version_id: UUID_PATTERN.test(versionId) ? versionId : '',
  })
  const runs = [...first.items]
  for (let page = 2; page <= first.pages; page += 1) {
    const result = await listIndexingRuns(organizationId, {
      page,
      page_size: QUERY_SIZE,
      status,
      document_version_id: UUID_PATTERN.test(versionId) ? versionId : '',
    })
    runs.push(...result.items)
  }
  const documents = await resolveRunDocuments(organizationId, runs, knownDocuments)
  return { runs, documents }
}

function isActive(run) {
  return ['PENDING', 'PROCESSING'].includes(run.status) ||
    ['QUEUED', 'RUNNING'].includes(run.job?.status)
}

function snapshotSummary(snapshot) {
  return `${snapshot.chunking_strategy || '—'} · ${snapshot.chunk_size ?? '—'} / ${snapshot.chunk_overlap ?? '—'} tokens`
}

export default function IndexingRunsPage() {
  const { activeOrganization } = useWorkspace()
  const organizationId = activeOrganization?.id
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const initialVersionFilter = searchParams.get('document_version_id') || ''
  const notify = useToast()
  const [runs, setRuns] = useState([])
  const [documents, setDocuments] = useState(new Map())
  const [loadedOrganizationId, setLoadedOrganizationId] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState(null)
  const [statusFilter, setStatusFilter] = useState('')
  const [versionFilter, setVersionFilter] = useState(initialVersionFilter)
  const [searchText, setSearchText] = useState('')
  const [sortBy, setSortBy] = useState('created_at')
  const [page, setPage] = useState(1)
  const [requestOpen, setRequestOpen] = useState(false)
  const [confirmRun, setConfirmRun] = useState(null)
  const [actingRunId, setActingRunId] = useState('')
  const requestId = useRef(0)
  const inFlight = useRef(false)
  const loadedOrganizationRef = useRef('')
  const organizationRef = useRef(organizationId)
  const documentsRef = useRef(new Map())

  useEffect(() => {
    organizationRef.current = organizationId
  }, [organizationId])

  useEffect(() => {
    setVersionFilter(initialVersionFilter)
  }, [initialVersionFilter])

  const refresh = useCallback(async () => {
    if (!organizationId || inFlight.current) return
    inFlight.current = true
    const id = ++requestId.current
    const scope = organizationId
    setError(null)
    if (loadedOrganizationRef.current !== scope) setLoading(true)
    else setRefreshing(true)
    try {
      const result = await loadRuns(
        scope,
        statusFilter,
        versionFilter,
        documentsRef.current,
      )
      if (id !== requestId.current || scope !== organizationRef.current) return
      setRuns(result.runs)
      setDocuments(result.documents)
      documentsRef.current = result.documents
      setLoadedOrganizationId(scope)
      loadedOrganizationRef.current = scope
    } catch (loadError) {
      if (id === requestId.current && scope === organizationRef.current) setError(loadError)
    } finally {
      if (id === requestId.current) {
        inFlight.current = false
        setLoading(false)
        setRefreshing(false)
      }
    }
  }, [organizationId, statusFilter, versionFilter])

  useEffect(() => {
    requestId.current += 1
    setRuns([])
    setDocuments(new Map())
    documentsRef.current = new Map()
    setLoadedOrganizationId('')
    loadedOrganizationRef.current = ''
    setPage(1)
    setConfirmRun(null)
    setRequestOpen(false)
    inFlight.current = false
    void refresh()
    return () => {
      requestId.current += 1
      inFlight.current = false
    }
  }, [organizationId, statusFilter, versionFilter, refresh])

  const hasActiveRuns = runs.some(isActive)
  useEffect(() => {
    if (!hasActiveRuns || loadedOrganizationId !== organizationId) return undefined
    const timer = window.setInterval(() => void refresh(), 4000)
    return () => window.clearInterval(timer)
  }, [hasActiveRuns, loadedOrganizationId, organizationId, refresh])

  const filteredRuns = useMemo(() => {
    const term = searchText.trim().toLowerCase()
    const matched = runs.filter((run) => {
      if (
        versionFilter &&
        !UUID_PATTERN.test(versionFilter) &&
        !run.document_version_id.toLowerCase().includes(versionFilter.toLowerCase())
      ) return false
      if (!term) return true
      const metadata = documents.get(run.document_version_id)
      return [
        run.id,
        run.document_version_id,
        metadata?.document.title,
        metadata?.version.original_filename,
        metadata ? `v${metadata.version.version_number}` : '',
      ].some((value) => value?.toLowerCase().includes(term))
    })
    return [...matched].sort((left, right) => {
      if (sortBy === 'status') return left.status.localeCompare(right.status)
      if (sortBy === 'chunks') return right.total_chunks - left.total_chunks
      return new Date(right.created_at) - new Date(left.created_at)
    })
  }, [documents, runs, searchText, sortBy, versionFilter])
  const pageCount = Math.ceil(filteredRuns.length / PAGE_SIZE)
  const visibleRuns = filteredRuns.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)
  const scoped = loadedOrganizationId === organizationId

  useEffect(() => {
    if (pageCount && page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  async function runAction(action) {
    if (!confirmRun) return
    setActingRunId(confirmRun.id)
    try {
      if (action === 'retry') {
        await retryIndexingRun(organizationId, confirmRun.id)
        notify('Retry queued. The response confirms acceptance, not completion.')
      } else {
        await cancelIndexingRun(organizationId, confirmRun.id)
        notify('Queued indexing job cancelled.')
      }
      setConfirmRun(null)
      await refresh()
    } catch (actionError) {
      notify(actionError.message, 'error')
    } finally {
      setActingRunId('')
    }
  }

  function accepted(result) {
    const newRun = result.runs?.[0] || result
    if (result.reused?.length) {
      notify(`${result.reused.length} active or matching run(s) reused.`, 'info')
    } else {
      notify('Indexing accepted and queued. Processing will continue in the background.')
    }
    if (newRun?.id) navigate(`/indexing/runs/${newRun.id}`)
    void refresh()
  }

  return (
    <div className="page-stack indexing-page">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Knowledge operations</span>
          <h2>Indexing runs</h2>
          <p>Manage queued jobs and inspect outcomes for each exact document version.</p>
        </div>
        <div className="page-heading-actions">
          <Button disabled={loading} loading={refreshing} onClick={() => void refresh()} variant="secondary">
            <RefreshCw aria-hidden="true" size={15} /> Refresh
          </Button>
          <Button onClick={() => setRequestOpen(true)}>Queue indexing</Button>
        </div>
      </section>

      <Card className="indexing-card">
        <div className="indexing-toolbar">
          <div className="indexing-search">
            <Search aria-hidden="true" size={16} />
            <Input
              aria-label="Search indexing runs"
              onChange={(event) => { setSearchText(event.target.value); setPage(1) }}
              placeholder="Search document, filename, version or run ID"
              value={searchText}
            />
          </div>
          <Select aria-label="Run status filter" value={statusFilter} onChange={(event) => { setStatusFilter(event.target.value); setPage(1) }}>
            <option value="">All run statuses</option>
            {['PENDING', 'PROCESSING', 'READY', 'FAILED', 'CANCELLED'].map((status) => <option key={status} value={status}>{status}</option>)}
          </Select>
          <Input
            aria-label="Filter by document version ID"
            onChange={(event) => { setVersionFilter(event.target.value.trim()); setPage(1) }}
            placeholder="Document version UUID"
            value={versionFilter}
          />
          <Select aria-label="Sort indexing runs" value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
            <option value="created_at">Newest first</option>
            <option value="status">Status</option>
            <option value="chunks">Most chunks</option>
          </Select>
        </div>

        {loading && !scoped ? (
          <div className="indexing-skeleton-list">{[1, 2, 3, 4].map((item) => <Skeleton height="58px" key={item} />)}</div>
        ) : error ? (
          <ErrorState title="Indexing runs unavailable" message={error.message} onRetry={() => void refresh()} />
        ) : visibleRuns.length ? (
          <Table className="indexing-table-wrap">
            <thead>
              <tr><th>Document / version</th><th>Configuration snapshot</th><th>Run / job</th><th>Stage</th><th>Pages</th><th>Chunks / vectors</th><th>Attempts</th><th>Duration</th><th>Created</th><th aria-label="Actions" /></tr>
            </thead>
            <tbody>
              {visibleRuns.map((run) => {
                const match = documents.get(run.document_version_id)
                return (
                  <tr key={run.id}>
                    <td className="indexing-document-cell">
                      <strong title={match?.document.title || run.document_version_id}>{match?.document.title || 'Document version'}</strong>
                      <small>{match ? `v${match.version.version_number} · ${match.version.original_filename}` : run.document_version_id}</small>
                      <small className="indexing-mono">Version ID: {run.document_version_id}</small>
                    </td>
                    <td>
                      <strong>{run.configuration_snapshot.name || 'Configuration'}</strong>
                      <small>{snapshotSummary(run.configuration_snapshot)}</small>
                    </td>
                    <td>
                      <Link className="text-link indexing-mono" to={`/indexing/runs/${run.id}`}>{run.id.slice(0, 8)}</Link>
                      <Badge variant={runStatusVariant(run.status)}>{run.status}</Badge>
                      <small>Job <span className="indexing-mono">{run.job?.id?.slice(0, 8) || '—'}</span> · {run.job?.status || '—'}</small>
                    </td>
                    <td>{stageLabel(run.current_stage)}</td>
                    <td>{run.extracted_pages} / {run.total_pages}</td>
                    <td>{run.total_chunks} / {run.total_embeddings}</td>
                    <td>{run.job?.attempt_count ?? 0} / {run.job?.max_attempts ?? 0}</td>
                    <td>{formatDuration(run.total_duration_ms)}</td>
                    <td>{formatDate(run.created_at)}</td>
                    <td>
                      <div className="table-action-row">
                        <Link aria-label="Inspect run" className="icon-button" to={`/indexing/runs/${run.id}`}><Eye size={15} /></Link>
                        {run.status === 'FAILED' ? <Button disabled={actingRunId === run.id} onClick={() => setConfirmRun({ ...run, action: 'retry' })} size="small" variant="secondary">Retry</Button> : null}
                        {run.job?.status === 'QUEUED' ? <Button disabled={actingRunId === run.id} onClick={() => setConfirmRun({ ...run, action: 'cancel' })} size="small" variant="ghost-danger">Cancel</Button> : null}
                      </div>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </Table>
        ) : (
          <EmptyState icon={Workflow} title={searchText || statusFilter || versionFilter ? 'No matching runs' : 'No indexing runs yet'} message="Queue indexing for one or more active document versions. The worker updates run status as processing progresses." action={<Button onClick={() => setRequestOpen(true)} size="small">Queue indexing</Button>} />
        )}
        {!loading && !error && filteredRuns.length > 0 ? (
          <div className="pagination">
            <span>{filteredRuns.length} runs</span>
            <div>
              <button aria-label="Previous page" className="icon-button" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))} type="button"><ChevronLeft size={16} /></button>
              <span>Page {page} of {Math.max(pageCount, 1)}</span>
              <button aria-label="Next page" className="icon-button" disabled={page >= pageCount} onClick={() => setPage((value) => value + 1)} type="button"><ChevronRight size={16} /></button>
            </div>
          </div>
        ) : null}
      </Card>

      <IndexingRequestDialog
        onAccepted={accepted}
        onClose={() => setRequestOpen(false)}
        open={requestOpen}
        organizationId={organizationId}
      />

      <Modal
        open={Boolean(confirmRun)}
        title={confirmRun?.action === 'retry' ? 'Retry this indexing run?' : 'Cancel queued indexing?'}
        description={confirmRun?.action === 'retry'
          ? 'The failed run will be queued again using its immutable configuration snapshot, subject to the remaining attempt limit.'
          : 'This cancels the queued job. No extraction or embedding work will be performed.'}
        onClose={() => setConfirmRun(null)}
        footer={
          <>
            <Button onClick={() => setConfirmRun(null)} variant="secondary">Keep run</Button>
            <Button
              loading={actingRunId === confirmRun?.id}
              onClick={() => void runAction(confirmRun?.action)}
              variant={confirmRun?.action === 'cancel' ? 'danger' : 'primary'}
            >
              {confirmRun?.action === 'retry' ? 'Retry run' : 'Cancel job'}
            </Button>
          </>
        }
      >
        <p className="indexing-mono">{confirmRun?.id}</p>
      </Modal>
    </div>
  )
}
