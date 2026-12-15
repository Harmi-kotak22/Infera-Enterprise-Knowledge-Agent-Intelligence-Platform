/* eslint-disable react-hooks/set-state-in-effect */
import { Info } from 'lucide-react'
import { useEffect, useState } from 'react'
import {
  createBatchIndexingRun,
  createIndexingRun,
  listIndexingConfigurations,
} from '../api/indexing'
import { listDocuments } from '../api/documents'
import {
  Button,
  ErrorState,
  Modal,
  Select,
  Skeleton,
} from './ui'

const EMPTY_VERSION_IDS = Object.freeze([])

export default function IndexingRequestDialog({
  open,
  onClose,
  organizationId,
  initialVersionIds = EMPTY_VERSION_IDS,
  versionOptions: suppliedVersions,
  onAccepted,
  title = 'Queue document indexing',
}) {
  const [documents, setDocuments] = useState([])
  const [configurations, setConfigurations] = useState([])
  const [selectedVersionIds, setSelectedVersionIds] = useState([])
  const [configurationId, setConfigurationId] = useState('')
  const [loading, setLoading] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [loadedScope, setLoadedScope] = useState('')
  const initialVersionKey = initialVersionIds.join(',')
  const suppliedVersionKey = suppliedVersions?.map((version) => version.id).join(',') || ''
  const hasSuppliedVersions = suppliedVersions !== undefined

  useEffect(() => {
    if (!open || !organizationId) return undefined
    let active = true
    setLoading(true)
    setError(null)
    setSelectedVersionIds(initialVersionKey ? initialVersionKey.split(',') : [])
    setLoadedScope('')
    Promise.all([
      listIndexingConfigurations(organizationId),
      (async () => {
        if (hasSuppliedVersions) return []
        const first = await listDocuments(organizationId, {
          page: 1,
          page_size: 100,
          lifecycle_status: 'ACTIVE',
        })
        const items = [...first.items]
        for (let page = 2; page <= first.pages; page += 1) {
          const result = await listDocuments(organizationId, {
            page,
            page_size: 100,
            lifecycle_status: 'ACTIVE',
          })
          items.push(...result.items)
        }
        return items
      })(),
    ])
      .then(([nextConfigurations, nextDocuments]) => {
        if (!active) return
        setConfigurations(nextConfigurations)
        setDocuments(nextDocuments)
        setLoadedScope(organizationId)
        const defaultConfig = nextConfigurations.find((item) => item.is_default)
        setConfigurationId(defaultConfig?.id || '')
      })
      .catch((loadError) => {
        if (active) setError(loadError)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [hasSuppliedVersions, initialVersionKey, open, organizationId, suppliedVersionKey])

  const versionOptions = suppliedVersions || documents
    .filter((document) => document.lifecycle_status === 'ACTIVE' && document.current_version)
    .map((document) => ({
      id: document.current_version.id,
      document_id: document.id,
      title: document.title,
      original_filename: document.current_version.original_filename,
      version_number: document.current_version.version_number,
      is_current: true,
    }))
  const safeScope = loadedScope === organizationId

  function toggleVersion(versionId) {
    setSelectedVersionIds((current) =>
      current.includes(versionId)
        ? current.filter((value) => value !== versionId)
        : current.length < 100
          ? [...current, versionId]
          : current,
    )
  }

  async function submit() {
    if (!selectedVersionIds.length || submitting) return
    setSubmitting(true)
    setError(null)
    try {
      const payload = {
        document_version_ids: selectedVersionIds,
        configuration_id: configurationId || null,
      }
      const result = selectedVersionIds.length === 1
        ? await createIndexingRun(organizationId, {
            document_version_id: selectedVersionIds[0],
            configuration_id: configurationId || null,
          })
        : await createBatchIndexingRun(organizationId, payload)
      onAccepted?.(result)
      onClose()
    } catch (requestError) {
      setError(requestError)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      title={title}
      description="Indexing is queued in the background. HTTP 202 means the request was accepted, not that processing has completed."
      onClose={() => { if (!submitting) onClose() }}
    >
      {loading || !safeScope ? (
        <div className="indexing-skeleton-list"><Skeleton height="42px" /><Skeleton height="180px" /></div>
      ) : error && !configurations.length ? (
        <ErrorState title="Indexing options unavailable" message={error.message} />
      ) : (
        <div className="modal-form">
          <Select
            label="Configuration"
            title="Leave the default configuration selected to use the organization's current default."
            value={configurationId}
            onChange={(event) => setConfigurationId(event.target.value)}
          >
            <option value="">Use organization default</option>
            {configurations.map((configuration) => (
              <option key={configuration.id} value={configuration.id}>
                {configuration.name}{configuration.is_default ? ' · Default' : ''}
              </option>
            ))}
          </Select>
          <div className="indexing-version-picker">
            <div className="indexing-version-picker-heading">
              <strong>Document versions</strong>
              <small>{selectedVersionIds.length} selected · select up to 100</small>
            </div>
            {versionOptions.length ? versionOptions.map((version) => (
              <label className="indexing-version-option" key={version.id}>
                <input
                  checked={selectedVersionIds.includes(version.id)}
                  disabled={
                    Boolean(suppliedVersions && initialVersionIds.length === 1) ||
                    (!selectedVersionIds.includes(version.id) && selectedVersionIds.length >= 100)
                  }
                  onChange={() => toggleVersion(version.id)}
                  type="checkbox"
                />
                <span>
                  <strong>{version.title || 'Document'}</strong>
                  <small>v{version.version_number} · {version.original_filename}</small>
                </span>
              </label>
            )) : (
              <p className="field-message">No active document versions are available.</p>
            )}
          </div>
          <p className="form-note">
            <Info aria-hidden="true" size={15} />
            A duplicate request may reuse an existing active run. Experimental configurations do not replace the operational default index.
          </p>
          {error ? <ErrorState title="Indexing request was not accepted" message={error.message} /> : null}
          <div className="modal-form-actions">
            <Button disabled={submitting} onClick={onClose} variant="secondary">Cancel</Button>
            <Button
              disabled={!selectedVersionIds.length || !configurations.length}
              loading={submitting}
              onClick={() => void submit()}
            >
              Queue {selectedVersionIds.length > 1 ? `${selectedVersionIds.length} versions` : 'indexing'}
            </Button>
          </div>
        </div>
      )}
    </Modal>
  )
}
