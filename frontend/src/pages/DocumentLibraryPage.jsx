/* eslint-disable react-hooks/set-state-in-effect */
import {
  Archive,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileText,
  FolderOpen,
  Layers3,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  archiveDocument,
  deleteDocument,
  getDocumentSummary,
  listDocuments,
  restoreDocument,
  retryDocumentDeletion,
  uploadBatchDocuments,
  uploadSingleDocument,
} from '../api/documents'
import { retryCompatibleFailedIndexing } from '../api/indexing'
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

const MAX_FILE_SIZE = 20 * 1024 * 1024
const MAX_BATCH_SIZE = 100 * 1024 * 1024
const MAX_FILES = 10

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  const index = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  )
  return `${(bytes / 1024 ** index).toFixed(index === 0 ? 0 : 1)} ${units[index]}`
}

function formatDate(value) {
  if (!value) return '—'
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function titleFromFilename(filename) {
  return filename.replace(/\.pdf$/i, '').replace(/[_-]+/g, ' ').trim()
}

function processingBadge(status) {
  if (status === 'PENDING') return <Badge variant="warning">Awaiting indexing</Badge>
  if (status === 'PROCESSING') return <Badge variant="warning">Indexing</Badge>
  if (status === 'READY') return <Badge variant="success">Indexed</Badge>
  if (status === 'FAILED') return <Badge variant="danger">Indexing failed</Badge>
  return <Badge>{status || 'Unknown'}</Badge>
}

function lifecycleBadge(status) {
  if (status === 'ARCHIVED') return <Badge variant="warning">Archived</Badge>
  if (status === 'DELETION_PENDING') return <Badge variant="danger">Deletion pending</Badge>
  return <Badge variant="success">Active</Badge>
}

function UploadDialog({ open, onClose, organizationId, teamMembers, role, onSuccess }) {
  const notify = useToast()
  const [entries, setEntries] = useState([])
  const [shared, setShared] = useState({
    description: '',
    category: '',
    tags: '',
    visibility: 'ORGANIZATION',
  })
  const [authorizedIds, setAuthorizedIds] = useState([])
  const [memberSearch, setMemberSearch] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [results, setResults] = useState([])
  const [error, setError] = useState('')
  const inputRef = useRef(null)

  useEffect(() => {
    if (!open) {
      setEntries([])
      setResults([])
      setError('')
      setSubmitting(false)
      setAuthorizedIds([])
      setMemberSearch('')
    }
  }, [open])

  function addFiles(fileList) {
    setError('')
    setResults([])
    const selected = Array.from(fileList)
    const existingSize = entries.reduce((sum, entry) => sum + entry.file.size, 0)
    let totalSize = existingSize
    const next = [...entries]
    for (const file of selected) {
      if (next.length >= MAX_FILES) {
        setError(`A batch can contain at most ${MAX_FILES} files.`)
        break
      }
      if (!file.name.toLowerCase().endsWith('.pdf')) {
        next.push({
          file,
          title: titleFromFilename(file.name),
          error: 'Only PDF files are accepted.',
        })
        continue
      }
      if (file.size === 0) {
        next.push({ file, title: titleFromFilename(file.name), error: 'PDF is empty.' })
        continue
      }
      if (file.size > MAX_FILE_SIZE) {
        next.push({
          file,
          title: titleFromFilename(file.name),
          error: `Exceeds the ${formatBytes(MAX_FILE_SIZE)} limit.`,
        })
        continue
      }
      totalSize += file.size
      if (totalSize > MAX_BATCH_SIZE) {
        setError(`The batch exceeds the ${formatBytes(MAX_BATCH_SIZE)} limit.`)
        break
      }
      next.push({ file, title: titleFromFilename(file.name), error: '' })
    }
    setEntries(next)
  }

  function removeEntry(index) {
    setEntries((current) => current.filter((_, itemIndex) => itemIndex !== index))
  }

  async function submit(event) {
    event.preventEvent?.()
    event.preventDefault()
    if (submitting) return
    const validEntries = entries.filter((entry) => !entry.error)
    if (!validEntries.length) {
      setError('Select at least one valid PDF.')
      return
    }
    setSubmitting(true)
    setError('')
    setResults([])

    try {
      const tags = shared.tags
        .split(',')
        .map((tag) => tag.trim())
        .filter(Boolean)
      const uniqueTags = [...new Set(tags.map((tag) => tag.toLowerCase()))]
        .map((key) => tags.find((tag) => tag.toLowerCase() === key))
        .filter(Boolean)

      if (validEntries.length === 1) {
        const entry = validEntries[0]
        const result = await uploadSingleDocument(organizationId, entry.file, {
          title: entry.title.trim() || titleFromFilename(entry.file.name),
          description: shared.description.trim() || null,
          category: shared.category.trim() || null,
          tags: uniqueTags,
          visibility: shared.visibility,
          authorized_membership_ids:
            shared.visibility === 'RESTRICTED' ? authorizedIds : [],
        })
        setResults([{ success: true, filename: entry.file.name, document: result }])
        notify('Document uploaded.')
      } else {
        const batchResult = await uploadBatchDocuments(
          organizationId,
          validEntries.map((entry) => ({
            file: entry.file,
            metadata: {
              title: entry.title.trim() || titleFromFilename(entry.file.name),
              description: shared.description.trim() || null,
              category: shared.category.trim() || null,
              tags: uniqueTags,
              visibility: shared.visibility,
              authorized_membership_ids:
                shared.visibility === 'RESTRICTED' ? authorizedIds : [],
            },
          })),
        )
        setResults(
          batchResult.results.map((item) => ({
            success: item.success,
            filename: item.filename,
            message: item.message,
            document: item.document,
          })),
        )
        notify(
          batchResult.succeeded
            ? `${batchResult.succeeded} upload${batchResult.succeeded === 1 ? '' : 's'} completed.`
            : 'No uploads completed.',
          batchResult.succeeded ? 'success' : 'error',
        )
      }
      await onSuccess()
    } catch (uploadError) {
      setError(uploadError.message)
    } finally {
      setSubmitting(false)
    }
  }

  const failedResults = results.filter((result) => !result.success)
  const memberOptions = (teamMembers || []).filter(
    (member) =>
      member.is_active &&
      member.profile.display_name
        .toLowerCase()
        .includes(memberSearch.toLowerCase()),
  )

  const footer = (
    <>
      <Button onClick={onClose} variant="secondary">
        Close
      </Button>
      {failedResults.length ? (
        <Button
          onClick={() => {
            setEntries((current) =>
              current.filter((entry) =>
                failedResults.some((result) => result.filename === entry.file.name),
              ),
            )
            setResults([])
          }}
          variant="secondary"
        >
          Keep failed for retry
        </Button>
      ) : null}
      <Button loading={submitting} onClick={submit} disabled={!entries.length}>
        Upload
      </Button>
    </>
  )

  return (
    <Modal
      open={open}
      title="Upload documents"
      description="Private PDF documents for this organization"
      onClose={onClose}
      footer={footer}
      className="document-modal document-upload-modal"
    >
      {role !== 'ADMIN' ? (
        <ErrorState title="Administrator access required" message="Only organization administrators can upload documents." />
      ) : (
        <div className="upload-layout">
          <div
            className="drop-zone"
            onClick={() => inputRef.current?.click()}
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault()
              addFiles(event.dataTransfer.files)
            }}
            role="button"
            tabIndex={0}
          >
            <Upload aria-hidden="true" size={22} />
            <strong>Drop PDF files here</strong>
            <span>or click to browse · 20 MB each · 10 files · 100 MB total</span>
            <input
              ref={inputRef}
              accept="application/pdf,.pdf"
              multiple
              onChange={(event) => addFiles(event.target.files)}
              type="file"
              hidden
            />
          </div>

          {entries.length ? (
            <div className="selected-files">
              {entries.map((entry, index) => (
                <div className="selected-file" key={`${entry.file.name}-${index}`}>
                  <FileText aria-hidden="true" size={18} />
                  <div className="selected-file-copy">
                    <strong>{entry.file.name}</strong>
                    <span>{formatBytes(entry.file.size)}</span>
                    {entry.error ? (
                      <span className="field-message field-message-error">{entry.error}</span>
                    ) : null}
                  </div>
                  <Input
                    aria-label={`Title for ${entry.file.name}`}
                    value={entry.title}
                    onChange={(event) =>
                      setEntries((current) =>
                        current.map((item, itemIndex) =>
                          itemIndex === index
                            ? { ...item, title: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                  <button
                    aria-label={`Remove ${entry.file.name}`}
                    className="icon-button"
                    onClick={() => removeEntry(index)}
                    type="button"
                  >
                    <X aria-hidden="true" size={16} />
                  </button>
                </div>
              ))}
            </div>
          ) : null}

          <div className="form-grid">
            <Input
              label="Description"
              value={shared.description}
              onChange={(event) =>
                setShared((current) => ({ ...current, description: event.target.value }))
              }
            />
            <Input
              label="Category"
              value={shared.category}
              onChange={(event) =>
                setShared((current) => ({ ...current, category: event.target.value }))
              }
            />
            <Input
              label="Tags"
              hint="Separate tags with commas"
              value={shared.tags}
              onChange={(event) =>
                setShared((current) => ({ ...current, tags: event.target.value }))
              }
            />
            <Select
              label="Visibility"
              value={shared.visibility}
              onChange={(event) =>
                setShared((current) => ({ ...current, visibility: event.target.value }))
              }
            >
              <option value="ORGANIZATION">Organization-wide</option>
              <option value="RESTRICTED">Restricted</option>
            </Select>
          </div>

          {shared.visibility === 'RESTRICTED' ? (
            <div className="member-picker">
              <Input
                label="Authorized members"
                placeholder="Search active members"
                value={memberSearch}
                onChange={(event) => setMemberSearch(event.target.value)}
              />
              <p>
                Organization administrators always retain access. No selected members means
                administrator-only access.
              </p>
              <div className="member-picker-list">
                {memberOptions.map((member) => (
                  <label className="member-check" key={member.id}>
                    <input
                      checked={authorizedIds.includes(member.id)}
                      onChange={(event) =>
                        setAuthorizedIds((current) =>
                          event.target.checked
                            ? [...current, member.id]
                            : current.filter((id) => id !== member.id),
                        )
                      }
                      type="checkbox"
                    />
                    <span>
                      <strong>{member.profile.display_name}</strong>
                      <small>{member.role === 'ADMIN' ? 'Administrator' : 'Member'}</small>
                    </span>
                  </label>
                ))}
              </div>
            </div>
          ) : null}

          {error ? <ErrorState title="Upload could not start" message={error} /> : null}
          {results.length ? (
            <div className="upload-results">
              {results.map((result, index) => (
                <div
                  className={`upload-result ${result.success ? 'success' : 'error'}`}
                  key={`${result.filename}-${index}`}
                >
                  {result.success ? 'Uploaded' : 'Failed'}: {result.filename}
                  {!result.success ? ` — ${result.message}` : ''}
                </div>
              ))}
            </div>
          ) : null}
        </div>
      )}
    </Modal>
  )
}

export default function DocumentLibraryPage() {
  const { activeOrganization, role, teamMembers } = useWorkspace()
  const notify = useToast()
  const organizationId = activeOrganization?.id
  const [documents, setDocuments] = useState([])
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('')
  const [visibility, setVisibility] = useState('')
  const [processingStatus, setProcessingStatus] = useState('')
  const [lifecycleStatus, setLifecycleStatus] = useState('')
  const [sortBy, setSortBy] = useState('updated_at')
  const [sortOrder, setSortOrder] = useState('desc')
  const [page, setPage] = useState(1)
  const [pageSize] = useState(20)
  const [pagination, setPagination] = useState({
    total: 0,
    pages: 0,
  })
  const [uploadOpen, setUploadOpen] = useState(false)
  const [actionDocument, setActionDocument] = useState(null)
  const [actionType, setActionType] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [actionError, setActionError] = useState('')
  const [acting, setActing] = useState(false)
  const [indexingVersion, setIndexingVersion] = useState(null)
  const [retryingVersionId, setRetryingVersionId] = useState('')
  const requestVersion = useRef(0)

  useEffect(() => {
    const timeout = window.setTimeout(() => setSearch(searchInput.trim()), 350)
    return () => window.clearTimeout(timeout)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [search, category, visibility, processingStatus, lifecycleStatus, sortBy, sortOrder])

  useEffect(() => {
    setDocuments([])
    setSummary(null)
    setError(null)
  }, [organizationId])

  const load = useCallback(async () => {
    if (!organizationId) return
    const version = ++requestVersion.current
    setLoading(true)
    setError(null)
    try {
      const [list, summaryResult] = await Promise.all([
        listDocuments(organizationId, {
          page,
          page_size: pageSize,
          search,
          category,
          visibility,
          processing_status: processingStatus,
          lifecycle_status: lifecycleStatus,
          sort_by: sortBy,
          sort_order: sortOrder,
        }),
        getDocumentSummary(organizationId),
      ])
      if (version !== requestVersion.current) return
      setDocuments(list.items)
      setPagination({ total: list.total, pages: list.pages })
      setSummary(summaryResult)
    } catch (loadError) {
      if (version !== requestVersion.current) return
      setError(loadError)
    } finally {
      if (version === requestVersion.current) setLoading(false)
    }
  }, [
    organizationId,
    page,
    pageSize,
    search,
    category,
    visibility,
    processingStatus,
    lifecycleStatus,
    sortBy,
    sortOrder,
  ])

  useEffect(() => {
    void load()
    return () => {
      requestVersion.current += 1
    }
  }, [load])

  useEffect(() => {
    if (!organizationId || role !== 'ADMIN') return undefined
    const hasPending = documents.some((document) =>
      document.lifecycle_status === 'ACTIVE' &&
      ['PENDING', 'PROCESSING'].includes(document.current_version?.processing_status),
    )
    if (!hasPending) return undefined
    const timer = window.setInterval(() => void load(), 5000)
    return () => window.clearInterval(timer)
  }, [documents, load, organizationId, role])

  function clearFilters() {
    setSearchInput('')
    setSearch('')
    setCategory('')
    setVisibility('')
    setProcessingStatus('')
    setLifecycleStatus('')
    setSortBy('updated_at')
    setSortOrder('desc')
  }

  async function retryFailedIndex(version) {
    setRetryingVersionId(version.id)
    try {
      await retryCompatibleFailedIndexing(organizationId, version.id)
      notify('Compatible failed run retry accepted and queued.')
      await load()
    } catch (retryError) {
      notify(retryError.message, 'error')
    } finally {
      setRetryingVersionId('')
    }
  }

  function askLifecycleAction(document, action) {
    setActionDocument(document)
    setActionType(action)
    setConfirmation('')
    setActionError('')
  }

  async function confirmLifecycleAction() {
    if (!actionDocument || !actionType) return
    if (actionType === 'delete' && confirmation !== actionDocument.title && confirmation !== actionDocument.id) {
      setActionError('Enter the exact document title or document ID.')
      return
    }
    setActing(true)
    setActionError('')
    try {
      if (actionType === 'archive') {
        await archiveDocument(organizationId, actionDocument.id)
        notify('Document archived.')
      } else if (actionType === 'restore') {
        await restoreDocument(organizationId, actionDocument.id)
        notify('Document restored.')
      } else if (actionType === 'retry') {
        await retryDocumentDeletion(organizationId, actionDocument.id)
        notify('Deletion pending cleanup completed.')
      } else {
        await deleteDocument(organizationId, actionDocument.id, confirmation)
        notify('Document permanently deleted.')
      }
      setActionDocument(null)
      setActionType('')
      await load()
    } catch (actionFailure) {
      setActionError(actionFailure.message)
    } finally {
      setActing(false)
    }
  }

  const noDocuments = !loading && !error && documents.length === 0
  const categoryOptions = useMemo(
    () => [...new Set(documents.map((document) => document.category).filter(Boolean))],
    [documents],
  )

  return (
    <div className="page-stack">
      <section className="page-heading document-page-heading">
        <div>
          <span className="eyebrow">Knowledge</span>
          <h2>Document Library</h2>
          <p>Private PDFs available to this organization.</p>
        </div>
        <div className="page-heading-actions">
          <Button onClick={load} variant="secondary">
            <RefreshCw aria-hidden="true" size={15} />
            Refresh
          </Button>
          {role === 'ADMIN' ? (
            <Button onClick={() => setUploadOpen(true)}>
              <Upload aria-hidden="true" size={15} />
              Upload documents
            </Button>
          ) : null}
        </div>
      </section>

      <div className="document-summary-grid">
        <Card className="document-stat-card">
          <span>Active documents</span>
          {loading && !summary ? <Skeleton height="28px" width="70px" /> : <strong>{summary?.active_document_count ?? '—'}</strong>}
        </Card>
        <Card className="document-stat-card">
          <span>Retained storage</span>
          {loading && !summary ? <Skeleton height="28px" width="90px" /> : <strong>{formatBytes(summary?.total_retained_storage_bytes || 0)}</strong>}
        </Card>
        <Card className="document-stat-card">
          <span>Awaiting indexing</span>
          {loading && !summary ? <Skeleton height="28px" width="70px" /> : <strong>{summary?.processing_status_counts?.PENDING ?? '—'}</strong>}
        </Card>
        <Card className="document-stat-card">
          <span>Restricted documents</span>
          {loading && !summary ? <Skeleton height="28px" width="70px" /> : <strong>{summary?.restricted_document_count ?? '—'}</strong>}
        </Card>
      </div>

      <Card className="document-library-card">
        <div className="document-toolbar">
          <div className="document-search">
            <Search aria-hidden="true" size={16} />
            <input
              aria-label="Search documents"
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search title, filename, category or tags"
              value={searchInput}
            />
          </div>
          <div className="document-filter-row">
            {categoryOptions.length ? (
              <Select
                aria-label="Category filter"
                value={category}
                onChange={(event) => setCategory(event.target.value)}
              >
                <option value="">All categories</option>
                {categoryOptions.map((option) => (
                  <option key={option} value={option}>{option}</option>
                ))}
              </Select>
            ) : null}
            <Select
              aria-label="Visibility filter"
              value={visibility}
              onChange={(event) => setVisibility(event.target.value)}
            >
              <option value="">All visibility</option>
              <option value="ORGANIZATION">Organization-wide</option>
              <option value="RESTRICTED">Restricted</option>
            </Select>
            <Select
              aria-label="Processing status filter"
              value={processingStatus}
              onChange={(event) => setProcessingStatus(event.target.value)}
            >
              <option value="">Any processing status</option>
              <option value="PENDING">Awaiting indexing</option>
              <option value="PROCESSING">Processing</option>
              <option value="READY">Indexed</option>
              <option value="FAILED">Processing failed</option>
            </Select>
            {role === 'ADMIN' ? (
              <Select
                aria-label="Lifecycle filter"
                value={lifecycleStatus}
                onChange={(event) => setLifecycleStatus(event.target.value)}
              >
                <option value="">Active only</option>
                <option value="ACTIVE">Active</option>
                <option value="ARCHIVED">Archived</option>
                <option value="DELETION_PENDING">Deletion pending</option>
              </Select>
            ) : null}
            <Select
              aria-label="Sort documents"
              value={`${sortBy}:${sortOrder}`}
              onChange={(event) => {
                const [nextSort, nextOrder] = event.target.value.split(':')
                setSortBy(nextSort)
                setSortOrder(nextOrder)
              }}
            >
              <option value="updated_at:desc">Recently updated</option>
              <option value="updated_at:asc">Oldest updated</option>
              <option value="title:asc">Name A-Z</option>
              <option value="title:desc">Name Z-A</option>
              <option value="created_at:desc">Newest created</option>
              <option value="created_at:asc">Oldest created</option>
              <option value="file_size:desc">Largest files</option>
              <option value="file_size:asc">Smallest files</option>
            </Select>
            <Button onClick={clearFilters} size="small" variant="ghost">
              Clear
            </Button>
          </div>
        </div>

        {loading ? (
          <div className="document-table-skeleton">
            {[1, 2, 3, 4].map((item) => <Skeleton height="58px" key={item} />)}
          </div>
        ) : error ? (
          <ErrorState
            title="Documents unavailable"
            message={error.message}
            onRetry={load}
          />
        ) : noDocuments ? (
          <EmptyState
            icon={FolderOpen}
            title={search || category || visibility || processingStatus ? 'No matching documents' : 'No documents yet'}
            message={
              role === 'ADMIN'
                ? 'Upload the first PDF to begin your organization library.'
                : 'No authorized documents are available in this organization.'
            }
            action={
              role === 'ADMIN' ? (
                <Button onClick={() => setUploadOpen(true)} size="small">
                  <Upload aria-hidden="true" size={14} /> Upload documents
                </Button>
              ) : null
            }
          />
        ) : (
          <Table>
            <thead>
              <tr>
                <th>Document</th>
                <th>Category</th>
                <th>Version</th>
                <th>Size</th>
                <th>Visibility</th>
                <th>Processing</th>
                <th>Lifecycle</th>
                <th>Updated</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {documents.map((document) => (
                <tr key={document.id}>
                  <td>
                    <Link className="document-title-link" to={`/documents/${document.id}`}>
                      <span className="document-icon"><FileText aria-hidden="true" size={17} /></span>
                      <span>
                        <strong>{document.title}</strong>
                        <small>{document.current_version?.original_filename || 'No current version'}</small>
                      </span>
                    </Link>
                  </td>
                  <td>{document.category || '—'}</td>
                  <td>{document.current_version ? `v${document.current_version.version_number}` : '—'}</td>
                  <td>{formatBytes(document.current_version?.file_size_bytes || 0)}</td>
                  <td>
                    <Badge variant={document.visibility === 'RESTRICTED' ? 'warning' : 'neutral'}>
                      {document.visibility === 'RESTRICTED' ? 'Restricted' : 'Organization'}
                    </Badge>
                  </td>
                  <td>{processingBadge(document.current_version?.processing_status)}</td>
                  <td>{lifecycleBadge(document.lifecycle_status)}</td>
                  <td>{formatDate(document.updated_at)}</td>
                  <td>
                    <div className="table-action-row">
                      <Link aria-label={`Open ${document.title}`} className="icon-button" to={`/documents/${document.id}`}>
                        <Eye aria-hidden="true" size={16} />
                      </Link>
                      {role === 'ADMIN' && document.lifecycle_status === 'ACTIVE' ? (
                        document.current_version ? (
                          <button
                            aria-label={`${document.current_version.processing_status === 'FAILED' ? 'Retry indexing' : 'Index'} current version of ${document.title}`}
                            className="icon-button"
                            disabled={retryingVersionId === document.current_version.id}
                            onClick={() => document.current_version.processing_status === 'FAILED'
                              ? void retryFailedIndex(document.current_version)
                              : setIndexingVersion({
                                  ...document.current_version,
                                  document_id: document.id,
                                  title: document.title,
                                })}
                            title={document.current_version.processing_status === 'FAILED' ? 'Retry failed run using the current default configuration' : 'Index current version or choose a configuration'}
                            type="button"
                          >
                            <Layers3 aria-hidden="true" size={16} />
                          </button>
                        ) : null
                      ) : null}
                      {role === 'ADMIN' && document.lifecycle_status === 'ACTIVE' ? (
                        <button
                          aria-label={`Archive ${document.title}`}
                          className="icon-button"
                          onClick={() => askLifecycleAction(document, 'archive')}
                          type="button"
                        >
                          <Archive aria-hidden="true" size={16} />
                        </button>
                      ) : null}
                      {role === 'ADMIN' && document.lifecycle_status === 'ARCHIVED' ? (
                        <>
                          <button
                            aria-label={`Restore ${document.title}`}
                            className="icon-button"
                            onClick={() => askLifecycleAction(document, 'restore')}
                            type="button"
                          >
                            <RefreshCw aria-hidden="true" size={16} />
                          </button>
                          <button
                            aria-label={`Delete ${document.title}`}
                            className="icon-button"
                            onClick={() => askLifecycleAction(document, 'delete')}
                            type="button"
                          >
                            <Trash2 aria-hidden="true" size={16} />
                          </button>
                        </>
                      ) : null}
                      {role === 'ADMIN' && document.lifecycle_status === 'DELETION_PENDING' ? (
                        <button
                          aria-label={`Retry deletion for ${document.title}`}
                          className="icon-button"
                          onClick={() => askLifecycleAction(document, 'retry')}
                          type="button"
                        >
                          <Trash2 aria-hidden="true" size={16} />
                        </button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}

        {!loading && !error && pagination.pages > 1 ? (
          <div className="pagination">
            <span>{pagination.total} documents</span>
            <div>
              <button
                aria-label="Previous page"
                className="icon-button"
                disabled={page === 1}
                onClick={() => setPage((current) => Math.max(1, current - 1))}
                type="button"
              >
                <ChevronLeft aria-hidden="true" size={16} />
              </button>
              <span>Page {page} of {pagination.pages}</span>
              <button
                aria-label="Next page"
                className="icon-button"
                disabled={page >= pagination.pages}
                onClick={() => setPage((current) => current + 1)}
                type="button"
              >
                <ChevronRight aria-hidden="true" size={16} />
              </button>
            </div>
          </div>
        ) : null}
      </Card>

      {role === 'ADMIN' ? (
        <UploadDialog
          open={uploadOpen}
          onClose={() => setUploadOpen(false)}
          organizationId={organizationId}
          teamMembers={teamMembers}
          role={role}
          onSuccess={load}
        />
      ) : null}

      {role === 'ADMIN' ? (
        <IndexingRequestDialog
          initialVersionIds={indexingVersion ? [indexingVersion.id] : []}
          onAccepted={(result) => {
            notify(result.reused?.length ? 'Matching indexing run reused.' : 'Indexing accepted and queued.')
            setIndexingVersion(null)
            void load()
          }}
          onClose={() => setIndexingVersion(null)}
          open={Boolean(indexingVersion)}
          organizationId={organizationId}
          title="Index document version"
          versionOptions={indexingVersion ? [indexingVersion] : []}
        />
      ) : null}

      <Modal
        open={Boolean(actionDocument)}
        title={
          actionType === 'archive'
            ? 'Archive document?'
            : actionType === 'restore'
              ? 'Restore document?'
              : actionType === 'retry'
                ? 'Retry permanent deletion?'
                : 'Permanently delete document?'
        }
        description={
          actionType === 'archive'
            ? 'Members will lose access. Historical versions and storage objects will be retained.'
            : actionType === 'restore'
              ? 'Restore this document and its permissions to the active library.'
              : actionType === 'retry'
                ? 'Retry cleanup of retained storage objects while keeping the document pending until complete.'
                : 'This removes every retained version and cannot be undone.'
        }
        onClose={() => setActionDocument(null)}
        footer={
          <>
            <Button onClick={() => setActionDocument(null)} variant="secondary">Cancel</Button>
            <Button
              loading={acting}
              onClick={confirmLifecycleAction}
              variant={actionType === 'delete' ? 'danger' : 'primary'}
            >
              {actionType === 'archive'
                ? 'Archive'
                : actionType === 'restore'
                  ? 'Restore'
                  : actionType === 'retry'
                    ? 'Retry deletion'
                    : 'Delete permanently'}
            </Button>
          </>
        }
      >
        {actionDocument ? (
          <div className="confirm-document">
            <FileText aria-hidden="true" size={20} />
            <strong>{actionDocument.title}</strong>
          </div>
        ) : null}
        {actionType === 'delete' ? (
          <Input
            label="Type the exact document title or document ID"
            value={confirmation}
            onChange={(event) => setConfirmation(event.target.value)}
          />
        ) : null}
        {actionError ? <ErrorState title="Action failed" message={actionError} /> : null}
      </Modal>
    </div>
  )
}
