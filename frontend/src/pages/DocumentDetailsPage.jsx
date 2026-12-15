/* eslint-disable react-hooks/set-state-in-effect */
import {
  Archive,
  Download,
  Eye,
  FileText,
  Layers3,
  RefreshCw,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  archiveDocument,
  deleteDocument,
  downloadDocumentPdf,
  getDocument,
  getDocumentPermissions,
  listDocumentActivity,
  listVersions,
  previewDocumentPdf,
  restoreDocument,
  updateDocumentMetadata,
  updateDocumentPermissions,
  uploadNewVersion,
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

function processingBadge(status) {
  if (status === 'PENDING') return <Badge variant="warning">Awaiting indexing</Badge>
  if (status === 'PROCESSING') return <Badge variant="warning">Indexing</Badge>
  if (status === 'READY') return <Badge variant="success">Indexed</Badge>
  if (status === 'FAILED') return <Badge variant="danger">Indexing failed</Badge>
  return <Badge>{status || 'Unknown'}</Badge>
}

function PdfPreviewModal({ open, onClose, organizationId, documentId, versionId, filename }) {
  const [url, setUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const requestVersion = useRef(0)

  useEffect(() => {
    if (!open) {
      setUrl('')
      setError(null)
      return undefined
    }
    const version = ++requestVersion.current
    setLoading(true)
    setError(null)
    previewDocumentPdf(organizationId, documentId, versionId)
      .then(({ blob }) => {
        if (version !== requestVersion.current) return
        const nextUrl = URL.createObjectURL(blob)
        setUrl(nextUrl)
      })
      .catch((loadError) => {
        if (version === requestVersion.current) setError(loadError)
      })
      .finally(() => {
        if (version === requestVersion.current) setLoading(false)
      })
    return () => {
      requestVersion.current += 1
    }
  }, [open, organizationId, documentId, versionId])

  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url)
    },
    [url],
  )

  function closePreview() {
    if (url) {
      URL.revokeObjectURL(url)
      setUrl('')
    }
    onClose()
  }

  return (
    <Modal
      open={open}
      title={`Preview · ${filename || 'Document'}`}
      onClose={closePreview}
      className="pdf-preview-modal"
    >
      {loading ? <Skeleton className="pdf-preview-skeleton" height="70vh" /> : null}
      {error ? <ErrorState title="Preview unavailable" message={error.message} /> : null}
      {url ? (
        <iframe
          className="pdf-preview-frame"
          src={url}
          title={`PDF preview: ${filename || 'Document'}`}
        />
      ) : null}
    </Modal>
  )
}

export default function DocumentDetailsPage() {
  const { documentId } = useParams()
  const navigate = useNavigate()
  const { activeOrganization, role, teamMembers } = useWorkspace()
  const notify = useToast()
  const organizationId = activeOrganization?.id
  const [document, setDocument] = useState(null)
  const [versions, setVersions] = useState([])
  const [permissions, setPermissions] = useState(null)
  const [activities, setActivities] = useState([])
  const [activityPage, setActivityPage] = useState({ page: 1, pages: 0 })
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [tab, setTab] = useState('overview')
  const [preview, setPreview] = useState(null)
  const [metadataOpen, setMetadataOpen] = useState(false)
  const [metadata, setMetadata] = useState({
    title: '',
    description: '',
    category: '',
    tags: '',
  })
  const [metadataError, setMetadataError] = useState('')
  const [savingMetadata, setSavingMetadata] = useState(false)
  const [versionOpen, setVersionOpen] = useState(false)
  const [versionFile, setVersionFile] = useState(null)
  const [changeNotes, setChangeNotes] = useState('')
  const [versionError, setVersionError] = useState('')
  const [uploadingVersion, setUploadingVersion] = useState(false)
  const [visibility, setVisibility] = useState('ORGANIZATION')
  const [authorizedIds, setAuthorizedIds] = useState([])
  const [permissionSearch, setPermissionSearch] = useState('')
  const [permissionError, setPermissionError] = useState('')
  const [savingPermissions, setSavingPermissions] = useState(false)
  const [lifecycleAction, setLifecycleAction] = useState('')
  const [deleteConfirmation, setDeleteConfirmation] = useState('')
  const [lifecycleError, setLifecycleError] = useState('')
  const [actingLifecycle, setActingLifecycle] = useState(false)
  const [indexingVersion, setIndexingVersion] = useState(null)
  const [indexingRequestOpen, setIndexingRequestOpen] = useState(false)
  const [retryingVersionId, setRetryingVersionId] = useState('')
  const requestVersion = useRef(0)

  const loadDetails = useCallback(async () => {
    if (!organizationId || !documentId) return
    const version = ++requestVersion.current
    setLoading(true)
    setError(null)
    try {
      const [documentResult, versionsResult] = await Promise.all([
        getDocument(organizationId, documentId),
        listVersions(organizationId, documentId, 1, 100),
      ])
      if (version !== requestVersion.current) return
      setDocument(documentResult)
      setVersions(versionsResult.items)
      setMetadata({
        title: documentResult.title || '',
        description: documentResult.description || '',
        category: documentResult.category || '',
        tags: (documentResult.tags || []).join(', '),
      })
      if (role === 'ADMIN') {
        const [permissionResult, activityResult] = await Promise.all([
          getDocumentPermissions(organizationId, documentId),
          listDocumentActivity(organizationId, documentId, 1, 20),
        ])
        if (version !== requestVersion.current) return
        setPermissions(permissionResult)
        setVisibility(permissionResult.visibility)
        setAuthorizedIds(
          permissionResult.authorized_members.map((member) => member.membership_id),
        )
        setActivities(activityResult.items)
        setActivityPage({ page: 1, pages: activityResult.pages })
      }
    } catch (loadError) {
      if (version === requestVersion.current) setError(loadError)
    } finally {
      if (version === requestVersion.current) setLoading(false)
    }
  }, [organizationId, documentId, role])

  useEffect(() => {
    setDocument(null)
    setVersions([])
    setPermissions(null)
    setActivities([])
    setPreview(null)
    void loadDetails()
    return () => {
      requestVersion.current += 1
    }
  }, [loadDetails])

  useEffect(() => {
    const hasPendingVersion = versions.some((version) =>
      ['PENDING', 'PROCESSING'].includes(version.processing_status),
    )
    if (
      !organizationId ||
      !documentId ||
      document?.lifecycle_status !== 'ACTIVE' ||
      !hasPendingVersion
    ) {
      return undefined
    }
    const timer = window.setInterval(() => void loadDetails(), 5000)
    return () => window.clearInterval(timer)
  }, [document?.lifecycle_status, documentId, loadDetails, organizationId, versions])

  async function saveMetadata(event) {
    event.preventDefault()
    if (savingMetadata) return
    setSavingMetadata(true)
    setMetadataError('')
    const tags = [...new Set(
      metadata.tags
        .split(',')
        .map((tag) => tag.trim())
        .filter(Boolean),
    )]
    try {
      await updateDocumentMetadata(organizationId, documentId, {
        title: metadata.title.trim(),
        description: metadata.description.trim() || null,
        category: metadata.category.trim() || null,
        tags,
      })
      notify('Document metadata updated.')
      setMetadataOpen(false)
      await loadDetails()
    } catch (saveError) {
      setMetadataError(saveError.message)
    } finally {
      setSavingMetadata(false)
    }
  }

  async function uploadVersion(event) {
    event.preventEvent?.()
    event.preventDefault()
    if (uploadingVersion) return
    if (!versionFile) {
      setVersionError('Select a PDF file.')
      return
    }
    if (!versionFile.name.toLowerCase().endsWith('.pdf')) {
      setVersionError('Only PDF files are accepted.')
      return
    }
    if (versionFile.size > MAX_FILE_SIZE) {
      setVersionError(`The PDF exceeds the ${formatBytes(MAX_FILE_SIZE)} limit.`)
      return
    }
    setUploadingVersion(true)
    setVersionError('')
    try {
      await uploadNewVersion(
        organizationId,
        documentId,
        versionFile,
        changeNotes,
      )
      notify('New version uploaded. Its status is Awaiting indexing.')
      setVersionOpen(false)
      setVersionFile(null)
      setChangeNotes('')
      await loadDetails()
    } catch (uploadError) {
      setVersionError(uploadError.message)
    } finally {
      setUploadingVersion(false)
    }
  }

  async function savePermissions() {
    if (savingPermissions) return
    if (visibility === 'ORGANIZATION') {
      const confirmed = window.confirm(
        'Organization-wide visibility grants all active organization members access. Continue?',
      )
      if (!confirmed) return
    }
    setSavingPermissions(true)
    setPermissionError('')
    try {
      const result = await updateDocumentPermissions(
        organizationId,
        documentId,
        {
          visibility,
          authorized_membership_ids:
            visibility === 'RESTRICTED' ? authorizedIds : [],
        },
      )
      setPermissions(result)
      setAuthorizedIds(
        result.authorized_members.map((member) => member.membership_id),
      )
      notify('Document permissions updated.')
      await loadDetails()
    } catch (saveError) {
      setPermissionError(saveError.message)
    } finally {
      setSavingPermissions(false)
    }
  }

  async function loadActivityPage(page) {
    if (!organizationId || role !== 'ADMIN') return
    try {
      const result = await listDocumentActivity(
        organizationId,
        documentId,
        page,
        20,
      )
      setActivities(result.items)
      setActivityPage({ page: result.page, pages: result.pages })
    } catch (loadError) {
      notify(loadError.message, 'error')
    }
  }

  async function retryFailedVersion(version) {
    setRetryingVersionId(version.id)
    try {
      await retryCompatibleFailedIndexing(organizationId, version.id)
      notify('Compatible failed run retry accepted and queued.')
      await loadDetails()
    } catch (retryError) {
      notify(retryError.message, 'error')
    } finally {
      setRetryingVersionId('')
    }
  }

  async function confirmLifecycleAction() {
    if (actingLifecycle) return
    if (
      lifecycleAction === 'delete' &&
      deleteConfirmation !== document.title &&
      deleteConfirmation !== document.id
    ) {
      setLifecycleError('Enter the exact document title or document ID.')
      return
    }
    setActingLifecycle(true)
    setLifecycleError('')
    try {
      if (lifecycleAction === 'archive') {
        await archiveDocument(organizationId, documentId)
        notify('Document archived.')
      } else if (lifecycleAction === 'restore') {
        await restoreDocument(organizationId, documentId)
        notify('Document restored.')
      } else if (lifecycleAction === 'delete') {
        await deleteDocument(organizationId, documentId, deleteConfirmation)
        notify('Document permanently deleted.')
        navigate('/documents', { replace: true })
        return
      }
      setLifecycleAction('')
      setDeleteConfirmation('')
      await loadDetails()
    } catch (actionError) {
      setLifecycleError(actionError.message)
    } finally {
      setActingLifecycle(false)
    }
  }

  if (loading && !document) {
    return (
      <div className="page-stack">
        <Skeleton height="42px" width="280px" />
        <Card><div className="document-details-skeleton"><Skeleton height="100px" /><Skeleton height="240px" /></div></Card>
      </div>
    )
  }

  if (error) {
    return (
      <ErrorState
        title="Document unavailable"
        message={error.message}
        onRetry={loadDetails}
      />
    )
  }

  if (!document) return null
  const currentVersion = document.current_version
  const canIndex = role === 'ADMIN' && document.lifecycle_status === 'ACTIVE'
  const indexingVersionOption = indexingVersion
    ? { ...indexingVersion, document_id: document.id, title: document.title }
    : null
  const memberOptions = (teamMembers || []).filter(
    (member) =>
      member.is_active &&
      member.profile.display_name
        .toLowerCase()
        .includes(permissionSearch.toLowerCase()),
  )

  return (
    <div className="page-stack">
      <section className="page-heading document-details-heading">
        <div>
          <span className="eyebrow">Document details</span>
          <h2>{document.title}</h2>
          <p>{document.category || 'Uncategorized'} · Updated {formatDate(document.updated_at)}</p>
        </div>
        <div className="page-heading-actions">
          {role === 'ADMIN' ? (
            <>
              {document.lifecycle_status === 'ACTIVE' ? (
                <Button onClick={() => setLifecycleAction('archive')} variant="secondary">
                  <Archive aria-hidden="true" size={15} /> Archive
                </Button>
              ) : null}
              {document.lifecycle_status === 'ARCHIVED' ? (
                <>
                  <Button onClick={() => setLifecycleAction('restore')} variant="secondary">
                    <RefreshCw aria-hidden="true" size={15} /> Restore
                  </Button>
                  <Button onClick={() => setLifecycleAction('delete')} variant="danger">
                    <Trash2 aria-hidden="true" size={15} /> Delete
                  </Button>
                </>
              ) : null}
            </>
          ) : null}
          {currentVersion ? (
            <>
              <Button
                onClick={() =>
                  setPreview({
                    versionId: null,
                    filename: currentVersion.original_filename,
                  })
                }
                variant="secondary"
              >
                <Eye aria-hidden="true" size={15} /> Preview
              </Button>
              <Button
                onClick={() =>
                  downloadDocumentPdf(
                    organizationId,
                    documentId,
                    null,
                    currentVersion.original_filename,
                  )
                }
              >
                <Download aria-hidden="true" size={15} /> Download
              </Button>
            </>
          ) : null}
          {canIndex && currentVersion ? (
            <Button
              disabled={retryingVersionId === currentVersion.id}
              onClick={() => currentVersion.processing_status === 'FAILED'
                ? void retryFailedVersion(currentVersion)
                : (() => {
                    setIndexingVersion(currentVersion)
                    setIndexingRequestOpen(true)
                  })()}
              variant="secondary"
            >
              <Layers3 aria-hidden="true" size={15} />
              {currentVersion.processing_status === 'FAILED' ? 'Retry failed indexing' : 'Index current version'}
            </Button>
          ) : null}
          {role === 'ADMIN' ? (
            <Link
              className="button button-secondary"
              to={`/indexing/runs?document_version_id=${currentVersion?.id || ''}`}
            >
              Indexing history
            </Link>
          ) : null}
        </div>
      </section>

      <div className="document-summary-grid document-details-summary">
        <Card className="document-stat-card">
          <span>Visibility</span>
          <strong>{document.visibility === 'RESTRICTED' ? 'Restricted' : 'Organization-wide'}</strong>
        </Card>
        <Card className="document-stat-card">
          <span>Lifecycle</span>
          <strong>{document.lifecycle_status === 'ACTIVE' ? 'Active' : document.lifecycle_status}</strong>
        </Card>
        <Card className="document-stat-card">
          <span>Current processing</span>
          <strong>{currentVersion ? processingBadge(currentVersion.processing_status) : '—'}</strong>
        </Card>
        <Card className="document-stat-card">
          <span>Current version</span>
          <strong>{currentVersion ? `v${currentVersion.version_number}` : '—'}</strong>
        </Card>
      </div>

      <Card className="document-details-card">
        <div className="tab-list" role="tablist">
          {['overview', 'versions', ...(role === 'ADMIN' ? ['permissions', 'activity'] : [])].map(
            (tabName) => (
              <button
                aria-selected={tab === tabName}
                className={`tab-button ${tab === tabName ? 'active' : ''}`}
                key={tabName}
                onClick={() => setTab(tabName)}
                role="tab"
                type="button"
              >
                {tabName[0].toUpperCase() + tabName.slice(1)}
              </button>
            ),
          )}
        </div>

        {tab === 'overview' ? (
          <div className="detail-overview-grid">
            <div>
              <h3>Metadata</h3>
              <dl className="detail-list">
                <div><dt>Title</dt><dd>{document.title}</dd></div>
                <div><dt>Description</dt><dd>{document.description || '—'}</dd></div>
                <div><dt>Category</dt><dd>{document.category || '—'}</dd></div>
                <div><dt>Tags</dt><dd>{document.tags?.length ? document.tags.join(', ') : '—'}</dd></div>
              </dl>
              {role === 'ADMIN' ? (
                <Button onClick={() => setMetadataOpen(true)} size="small" variant="secondary">
                  Edit metadata
                </Button>
              ) : null}
            </div>
            <div>
              <h3>Current version</h3>
              {currentVersion ? (
                <>
                  <dl className="detail-list">
                    <div><dt>Filename</dt><dd>{currentVersion.original_filename}</dd></div>
                    <div><dt>Version</dt><dd>v{currentVersion.version_number}</dd></div>
                    <div><dt>File size</dt><dd>{formatBytes(currentVersion.file_size_bytes)}</dd></div>
                    <div><dt>Pages</dt><dd>{currentVersion.page_count}</dd></div>
                    <div><dt>Uploader</dt><dd>{currentVersion.uploader_name}</dd></div>
                    <div><dt>Uploaded</dt><dd>{formatDate(currentVersion.created_at)}</dd></div>
                    <div><dt>Change notes</dt><dd>{currentVersion.change_notes || '—'}</dd></div>
                  </dl>
                  <div className="document-indexing-actions">
                    {canIndex ? (
                      <Button
                        disabled={retryingVersionId === currentVersion.id}
                        onClick={() => currentVersion.processing_status === 'FAILED'
                          ? void retryFailedVersion(currentVersion)
                          : (() => {
                              setIndexingVersion(currentVersion)
                              setIndexingRequestOpen(true)
                            })()}
                        size="small"
                        variant="secondary"
                      >
                        <Layers3 aria-hidden="true" size={14} />
                        {currentVersion.processing_status === 'FAILED' ? 'Retry failed indexing' : 'Index or reindex this version'}
                      </Button>
                    ) : null}
                    {role === 'ADMIN' ? (
                      <Link className="button button-small button-ghost" to={`/indexing/runs?document_version_id=${currentVersion.id}`}>
                        View indexing history
                      </Link>
                    ) : null}
                  </div>
                </>
              ) : (
                <EmptyState icon={FileText} title="No current version" message="This document has no PDF version." />
              )}
            </div>
          </div>
        ) : null}

        {tab === 'versions' ? (
          <div className="version-tab">
            <div className="tab-heading">
              <div>
                <h3>Version history</h3>
                <p>Every retained PDF version remains available under the document permissions.</p>
              </div>
              {role === 'ADMIN' && document.lifecycle_status === 'ACTIVE' ? (
                <Button onClick={() => setVersionOpen(true)} size="small">
                  <Upload aria-hidden="true" size={14} /> Upload new version
                </Button>
              ) : null}
            </div>
            {versions.length ? (
              <Table>
                <thead>
                  <tr>
                    <th>Version</th>
                    <th>Filename</th>
                    <th>Size</th>
                    <th>Uploader</th>
                    <th>Uploaded</th>
                    <th>Status</th>
                    <th aria-label="Actions" />
                  </tr>
                </thead>
                <tbody>
                  {versions.map((version) => (
                    <tr key={version.id}>
                      <td>
                        <strong>v{version.version_number}</strong>
                        {version.is_current ? <Badge variant="purple">Current</Badge> : null}
                      </td>
                      <td>{version.original_filename}</td>
                      <td>{formatBytes(version.file_size_bytes)}</td>
                      <td>{version.uploader_name}</td>
                      <td>{formatDate(version.uploaded_at)}</td>
                      <td>{processingBadge(version.processing_status)}</td>
                      <td>
                        <div className="table-action-row">
                          <button
                            aria-label={`Preview version ${version.version_number}`}
                            className="icon-button"
                            onClick={() =>
                              setPreview({
                                versionId: version.id,
                                filename: version.original_filename,
                              })
                            }
                            type="button"
                          >
                            <Eye aria-hidden="true" size={16} />
                          </button>
                          {role === 'ADMIN' && document.lifecycle_status === 'ACTIVE' ? (
                            <>
                              <button
                                aria-label={`Index or reindex version ${version.version_number}`}
                                className="icon-button"
                                onClick={() => {
                                  setIndexingVersion(version)
                                  setIndexingRequestOpen(true)
                                }}
                                title="Create a new run with a selected configuration"
                                type="button"
                              >
                                <Layers3 aria-hidden="true" size={16} />
                              </button>
                              {version.processing_status === 'FAILED' ? (
                                <button
                                  aria-label={`Retry failed indexing for version ${version.version_number}`}
                                  className="icon-button"
                                  disabled={retryingVersionId === version.id}
                                  onClick={() => void retryFailedVersion(version)}
                                  title="Retry a failed run compatible with the current default configuration"
                                  type="button"
                                >
                                  <RefreshCw aria-hidden="true" size={16} />
                                </button>
                              ) : null}
                              <Link
                                aria-label={`View indexing runs for version ${version.version_number}`}
                                className="icon-button"
                                title="View indexing history"
                                to={`/indexing/runs?document_version_id=${version.id}`}
                              >
                                <RefreshCw aria-hidden="true" size={16} />
                              </Link>
                            </>
                          ) : null}
                          <button
                            aria-label={`Download version ${version.version_number}`}
                            className="icon-button"
                            onClick={() =>
                              downloadDocumentPdf(
                                organizationId,
                                documentId,
                                version.id,
                                version.original_filename,
                              )
                            }
                            type="button"
                          >
                            <Download aria-hidden="true" size={16} />
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <EmptyState icon={FileText} title="No retained versions" message="No PDF versions are available." />
            )}
          </div>
        ) : null}

        {tab === 'permissions' && role === 'ADMIN' ? (
          <div className="permission-panel">
            <div className="tab-heading">
              <div>
                <h3>Document access</h3>
                <p>Changes apply to current and historical PDF versions.</p>
              </div>
            </div>
            {permissions ? (
              <>
                <Select
                  label="Visibility"
                  value={visibility}
                  onChange={(event) => setVisibility(event.target.value)}
                >
                  <option value="ORGANIZATION">Organization-wide</option>
                  <option value="RESTRICTED">Restricted</option>
                </Select>
                {visibility === 'ORGANIZATION' ? (
                  <div className="permission-note">
                    Every active organization member can access this document.
                  </div>
                ) : (
                  <>
                    <div className="permission-note">
                      Only organization administrators and selected active members can access
                      this document. An empty list grants administrator-only access.
                    </div>
                    <Input
                      label="Search members"
                      placeholder="Search active members"
                      value={permissionSearch}
                      onChange={(event) => setPermissionSearch(event.target.value)}
                    />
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
                  </>
                )}
                {permissionError ? <ErrorState title="Permission update failed" message={permissionError} /> : null}
                <Button loading={savingPermissions} onClick={savePermissions}>
                  Save permissions
                </Button>
              </>
            ) : (
              <ErrorState title="Permissions unavailable" message="Permission details could not be loaded." onRetry={loadDetails} />
            )}
          </div>
        ) : null}

        {tab === 'activity' && role === 'ADMIN' ? (
          <div className="activity-panel">
            <div className="tab-heading">
              <div>
                <h3>Activity history</h3>
                <p>Document changes and lifecycle events.</p>
              </div>
            </div>
            {activities.length ? (
              <div className="activity-list">
                {activities.map((activity, index) => (
                  <div className="activity-item" key={`${activity.created_at}-${index}`}>
                    <span className="activity-dot" />
                    <div>
                      <strong>{activity.action.replaceAll('_', ' ')}</strong>
                      <span>{activity.actor_name || 'Unknown actor'} · {formatDate(activity.created_at)}</span>
                      {activity.details?.changed_fields ? (
                        <small>Changed: {activity.details.changed_fields}</small>
                      ) : null}
                      {activity.details?.visibility ? (
                        <small>Visibility: {activity.details.visibility}</small>
                      ) : null}
                      {activity.details?.version_number ? (
                        <small>Version: v{activity.details.version_number}</small>
                      ) : null}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <EmptyState icon={RefreshCw} title="No activity" message="No document activity has been recorded." />
            )}
            {activityPage.pages > 1 ? (
              <div className="pagination">
                <span>Page {activityPage.page} of {activityPage.pages}</span>
                <div>
                  <button
                    aria-label="Previous activity page"
                    className="icon-button"
                    disabled={activityPage.page === 1}
                    onClick={() => loadActivityPage(activityPage.page - 1)}
                    type="button"
                  >
                    <X aria-hidden="true" size={16} />
                  </button>
                  <button
                    aria-label="Next activity page"
                    className="icon-button"
                    disabled={activityPage.page >= activityPage.pages}
                    onClick={() => loadActivityPage(activityPage.page + 1)}
                    type="button"
                  >
                    <RefreshCw aria-hidden="true" size={16} />
                  </button>
                </div>
              </div>
            ) : null}
          </div>
        ) : null}
      </Card>

      <PdfPreviewModal
        open={Boolean(preview)}
        onClose={() => setPreview(null)}
        organizationId={organizationId}
        documentId={documentId}
        versionId={preview?.versionId || null}
        filename={preview?.filename}
      />

      {role === 'ADMIN' ? (
        <IndexingRequestDialog
          initialVersionIds={indexingVersion ? [indexingVersion.id] : []}
          onAccepted={(result) => {
            notify(result.reused?.length ? 'Matching indexing run reused.' : 'Indexing accepted and queued.')
            setIndexingRequestOpen(false)
            setIndexingVersion(null)
            void loadDetails()
          }}
          onClose={() => {
            setIndexingRequestOpen(false)
            setIndexingVersion(null)
          }}
          open={indexingRequestOpen}
          organizationId={organizationId}
          title="Index exact document version"
          versionOptions={indexingVersionOption ? [indexingVersionOption] : []}
        />
      ) : null}

      <Modal
        open={metadataOpen}
        title="Edit document metadata"
        onClose={() => setMetadataOpen(false)}
        footer={
          <>
            <Button onClick={() => setMetadataOpen(false)} variant="secondary">Cancel</Button>
            <Button loading={savingMetadata} onClick={saveMetadata}>Save changes</Button>
          </>
        }
      >
        <form className="form-grid" onSubmit={saveMetadata}>
          <Input
            label="Title"
            required
            maxLength={255}
            value={metadata.title}
            onChange={(event) => setMetadata((current) => ({ ...current, title: event.target.value }))}
          />
          <Input
            label="Description"
            maxLength={2000}
            value={metadata.description}
            onChange={(event) => setMetadata((current) => ({ ...current, description: event.target.value }))}
          />
          <Input
            label="Category"
            maxLength={100}
            value={metadata.category}
            onChange={(event) => setMetadata((current) => ({ ...current, category: event.target.value }))}
          />
          <Input
            label="Tags"
            hint="Separate tags with commas"
            value={metadata.tags}
            onChange={(event) => setMetadata((current) => ({ ...current, tags: event.target.value }))}
          />
          {metadataError ? <ErrorState title="Update failed" message={metadataError} /> : null}
        </form>
      </Modal>

      <Modal
        open={versionOpen}
        title="Upload new version"
        description={`Existing current version: ${currentVersion ? `v${currentVersion.version_number}` : 'None'} · ${currentVersion?.original_filename || ''}`}
        onClose={() => setVersionOpen(false)}
        footer={
          <>
          <Button onClick={() => setVersionOpen(false)} variant="secondary">Cancel</Button>
            <Button loading={uploadingVersion} onClick={uploadVersion}>Upload new version</Button>
          </>
        }
      >
        <div className="version-upload-panel">
          <label className="file-picker">
            <Upload aria-hidden="true" size={18} />
            <span>
              <strong>{versionFile?.name || 'Choose a replacement PDF'}</strong>
              <small>{versionFile ? formatBytes(versionFile.size) : `Maximum ${formatBytes(MAX_FILE_SIZE)}`}</small>
            </span>
            <input
              accept="application/pdf,.pdf"
              onChange={(event) => setVersionFile(event.target.files?.[0] || null)}
              type="file"
            />
          </label>
          <Input
            label="Change notes"
            maxLength={2000}
            value={changeNotes}
            onChange={(event) => setChangeNotes(event.target.value)}
          />
          <div className="permission-note">
            The PDF becomes current after successful storage. Historical versions and
            document permissions are retained.
          </div>
          {versionError ? <ErrorState title="Upload failed" message={versionError} /> : null}
        </div>
      </Modal>

      <Modal
        open={Boolean(lifecycleAction)}
        title={
          lifecycleAction === 'archive'
            ? 'Archive document?'
            : lifecycleAction === 'restore'
              ? 'Restore document?'
              : 'Permanently delete document?'
        }
        description={
          lifecycleAction === 'delete'
            ? 'Every retained PDF version will be deleted. The backend must confirm storage cleanup before successful deletion.'
            : lifecycleAction === 'archive'
              ? 'Members will lose access while historical versions are retained.'
              : 'Restore this document and preserve its permissions and version history.'
        }
        onClose={() => setLifecycleAction('')}
        footer={
          <>
            <Button onClick={() => setLifecycleAction('')} variant="secondary">Cancel</Button>
            <Button
              loading={actingLifecycle}
              onClick={confirmLifecycleAction}
              variant={lifecycleAction === 'delete' ? 'danger' : 'primary'}
            >
              {lifecycleAction === 'archive'
                ? 'Archive'
                : lifecycleAction === 'restore'
                  ? 'Restore'
                  : 'Delete permanently'}
            </Button>
          </>
        }
      >
        {lifecycleAction === 'delete' ? (
          <Input
            label="Exact document title or document ID"
            value={deleteConfirmation}
            onChange={(event) => setDeleteConfirmation(event.target.value)}
          />
        ) : null}
        {lifecycleError ? <ErrorState title="Action failed" message={lifecycleError} /> : null}
      </Modal>
    </div>
  )
}
