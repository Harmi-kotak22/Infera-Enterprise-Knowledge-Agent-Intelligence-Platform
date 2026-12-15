/* eslint-disable react-hooks/set-state-in-effect */
import {
  Activity,
  Boxes,
  Clock3,
  RefreshCw,
  Sparkles,
  Workflow,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { getIndexingSummary, listIndexingRuns } from '../api/indexing'
import { resolveRunDocuments } from '../api/indexingDocuments'
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Skeleton,
  Table,
} from '../components/ui'
import { useWorkspace } from '../workspace/useWorkspace'
import { formatDate, formatDuration, runStatusVariant, stageLabel } from './indexingFormat'

const PAGE_SIZE = 100

function isActive(run) {
  return ['PENDING', 'PROCESSING'].includes(run.status) ||
    ['QUEUED', 'RUNNING'].includes(run.job?.status)
}

function StatCard({ icon: Icon, label, value, note, loading }) {
  return (
    <Card className="indexing-stat-card">
      <span className="indexing-stat-icon"><Icon aria-hidden="true" size={17} /></span>
      <span className="indexing-stat-label">{label}</span>
      {loading ? <Skeleton height="28px" width="72px" /> : <strong>{value ?? '—'}</strong>}
      {note ? <small>{note}</small> : null}
    </Card>
  )
}

export default function IndexingOverviewPage() {
  const { activeOrganization, role } = useWorkspace()
  const organizationId = activeOrganization?.id
  const [summary, setSummary] = useState(null)
  const [runs, setRuns] = useState([])
  const [documents, setDocuments] = useState(new Map())
  const [durationAverage, setDurationAverage] = useState(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState(null)
  const [loadedOrganizationId, setLoadedOrganizationId] = useState('')
  const requestId = useRef(0)
  const runningRequest = useRef(false)
  const runsRef = useRef([])
  const documentsRef = useRef(new Map())
  const loadedOrganizationRef = useRef('')
  const organizationRef = useRef(organizationId)
  const refreshRef = useRef(null)

  useEffect(() => {
    organizationRef.current = organizationId
  }, [organizationId])

  useEffect(() => {
    runsRef.current = runs
  }, [runs])

  const refresh = useCallback(async (full = true) => {
    if (!organizationId || runningRequest.current) return
    runningRequest.current = true
    const id = ++requestId.current
    const scope = organizationId
    const hadActive = runsRef.current.some(isActive)
    if (full || loadedOrganizationRef.current !== scope) setLoading(true)
    else setRefreshing(true)
    setError(null)
    try {
      const [nextSummary, firstPage] = await Promise.all([
        getIndexingSummary(scope),
        listIndexingRuns(scope, { page: 1, page_size: PAGE_SIZE }),
      ])
      let nextRuns = [...firstPage.items]
      if (full) {
        for (let page = 2; page <= firstPage.pages; page += 1) {
          const result = await listIndexingRuns(scope, {
            page,
            page_size: PAGE_SIZE,
          })
          nextRuns.push(...result.items)
        }
      } else {
        const existingById = new Map(
          runsRef.current.map((run) => [run.id, run]),
        )
        for (const run of nextRuns) existingById.set(run.id, run)
        nextRuns = [...existingById.values()].sort(
          (left, right) => new Date(right.created_at) - new Date(left.created_at),
        )
      }
      const nextDocuments = full
        ? await resolveRunDocuments(scope, nextRuns)
        : documentsRef.current
      if (id !== requestId.current || scope !== organizationRef.current) return
      const successful = nextRuns.filter(
        (run) => run.status === 'READY' && run.total_duration_ms !== null,
      )
      const average = successful.length
        ? successful.reduce((total, run) => total + run.total_duration_ms, 0) /
          successful.length
        : null
      setSummary(nextSummary)
      setRuns(nextRuns)
      runsRef.current = nextRuns
      if (full) {
        setDocuments(nextDocuments)
        documentsRef.current = nextDocuments
        setDurationAverage(average)
      }
      setLoadedOrganizationId(scope)
      loadedOrganizationRef.current = scope
      if (!full && hadActive && !nextRuns.some(isActive)) {
        window.setTimeout(() => {
          if (refreshRef.current) void refreshRef.current(true)
        }, 0)
      }
    } catch (loadError) {
      if (id === requestId.current && scope === organizationRef.current) setError(loadError)
    } finally {
      if (id === requestId.current) {
        setLoading(false)
        setRefreshing(false)
        runningRequest.current = false
      }
    }
  }, [organizationId])

  useEffect(() => {
    refreshRef.current = refresh
  }, [refresh])

  useEffect(() => {
    setSummary(null)
    setRuns([])
    setDocuments(new Map())
    setDurationAverage(null)
    documentsRef.current = new Map()
    setLoadedOrganizationId('')
    loadedOrganizationRef.current = ''
    setError(null)
    runningRequest.current = false
    void refresh(true)
    return () => {
      requestId.current += 1
      runningRequest.current = false
    }
  }, [organizationId, refresh])

  const hasActiveRuns = runs.some(isActive)
  useEffect(() => {
    if (!hasActiveRuns || loadedOrganizationId !== organizationId) return undefined
    const timer = window.setInterval(() => void refresh(false), 4000)
    return () => window.clearInterval(timer)
  }, [hasActiveRuns, loadedOrganizationId, organizationId, refresh])

  const scoped = loadedOrganizationId === organizationId
  const visibleRuns = scoped ? runs : []
  const visibleSummary = scoped ? summary : null
  const recentRuns = visibleRuns.slice(0, 8)
  const successfulRuns = visibleRuns.filter((run) => run.status === 'READY')
  const chunkTotal = successfulRuns.reduce((total, run) => total + run.total_chunks, 0)
  const embeddingTotal = successfulRuns.reduce(
    (total, run) => total + run.total_embeddings,
    0,
  )

  return (
    <div className="page-stack indexing-page">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Knowledge operations</span>
          <h2>Indexing overview</h2>
          <p>Monitor document versions and indexing experiments for this organization.</p>
        </div>
        <div className="page-heading-actions">
          <Button
            disabled={loading}
            loading={refreshing}
            onClick={() => void refresh(true)}
            variant="secondary"
          >
            <RefreshCw aria-hidden="true" size={15} /> Refresh
          </Button>
          {role === 'ADMIN' ? (
            <Link className="button button-primary" to="/indexing/runs">Manage runs</Link>
          ) : null}
        </div>
      </section>

      {error ? (
        <ErrorState title="Indexing overview unavailable" message={error.message} onRetry={() => void refresh(true)} />
      ) : null}

      <section aria-label="Document version status" className="indexing-section">
        <div className="indexing-section-heading">
          <div><h3>Document versions</h3><p>Operational status of each retained PDF version.</p></div>
        </div>
        <div className="indexing-stat-grid">
          <StatCard icon={Sparkles} label="Indexed versions" value={visibleSummary?.ready_versions} loading={loading && !visibleSummary} />
          <StatCard icon={Clock3} label="Pending" value={visibleSummary?.pending_versions} loading={loading && !visibleSummary} />
          <StatCard icon={Activity} label="Processing" value={visibleSummary?.processing_versions} loading={loading && !visibleSummary} />
          <StatCard icon={Workflow} label="Failed" value={visibleSummary?.failed_versions} loading={loading && !visibleSummary} />
        </div>
      </section>

      <section aria-label="Indexing run statistics" className="indexing-section">
        <div className="indexing-section-heading">
          <div><h3>Indexing runs and jobs</h3><p>Runs are experiments; a failed experimental run does not necessarily mean its document version is unavailable.</p></div>
        </div>
        <div className="indexing-stat-grid">
          <StatCard icon={Workflow} label="Successful runs" value={visibleSummary ? visibleSummary.run_counts?.READY ?? 0 : null} note="Historical successful runs" loading={loading && !visibleSummary} />
          <StatCard icon={Activity} label="Failed runs" value={visibleSummary ? visibleSummary.run_counts?.FAILED ?? 0 : null} loading={loading && !visibleSummary} />
          <StatCard icon={Clock3} label="Queued / active jobs" value={visibleSummary ? `${visibleSummary.job_counts?.QUEUED ?? 0} / ${visibleSummary.job_counts?.RUNNING ?? 0}` : null} loading={loading && !visibleSummary} />
          <StatCard icon={Boxes} label="Chunks / embeddings" value={scoped ? `${chunkTotal.toLocaleString()} / ${embeddingTotal.toLocaleString()}` : null} note="Across successful runs loaded" loading={loading && !scoped} />
        </div>
        <Card className="indexing-metric-strip">
          <span>Average successful run duration</span>
          <strong>{durationAverage === null ? '—' : formatDuration(durationAverage)}</strong>
          <small>Calculated from successful runs with a recorded duration.</small>
        </Card>
      </section>

      <Card className="indexing-card">
        <header className="indexing-card-heading">
          <div><h3>Recent indexing activity</h3><p>Latest runs and their persisted worker job status.</p></div>
          <Link className="text-link" to="/indexing/runs">View all runs</Link>
        </header>
        {loading && !scoped ? (
          <div className="indexing-skeleton-list">{[1, 2, 3].map((item) => <Skeleton height="54px" key={item} />)}</div>
        ) : recentRuns.length ? (
          <Table className="indexing-table-wrap">
            <thead><tr><th>Document version</th><th>Run</th><th>Stage</th><th>Chunks</th><th>Job</th><th>Created</th></tr></thead>
            <tbody>
              {recentRuns.map((run) => {
                const match = documents.get(run.document_version_id)
                return (
                  <tr key={run.id}>
                    <td className="indexing-document-cell">
                      <strong title={match?.document.title || run.document_version_id}>
                        {match?.document.title || 'Document version'}
                      </strong>
                      <small>{match ? `v${match.version.version_number} · ${match.version.original_filename}` : run.document_version_id}</small>
                    </td>
                    <td><Link className="text-link indexing-mono" to={`/indexing/runs/${run.id}`}>{run.id.slice(0, 8)}</Link><Badge variant={runStatusVariant(run.status)}>{run.status}</Badge></td>
                    <td>{stageLabel(run.current_stage)}</td>
                    <td>{run.total_chunks.toLocaleString()} / {run.total_embeddings.toLocaleString()}</td>
                    <td><Badge variant={runStatusVariant(run.job?.status)}>{run.job?.status || '—'}</Badge></td>
                    <td>{formatDate(run.created_at)}</td>
                  </tr>
                )
              })}
            </tbody>
          </Table>
        ) : (
          <EmptyState icon={Workflow} title="No indexing activity yet" message="Upload a PDF or create an indexing run to begin. Accepted runs appear here while the worker processes them." />
        )}
      </Card>
    </div>
  )
}
