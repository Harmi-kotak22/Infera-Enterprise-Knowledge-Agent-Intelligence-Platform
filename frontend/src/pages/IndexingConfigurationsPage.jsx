/* eslint-disable react-hooks/set-state-in-effect */
import { Check, Edit3, Info, Plus, RefreshCw, Settings2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createIndexingConfiguration,
  getIndexingConfiguration,
  listIndexingConfigurations,
  setDefaultIndexingConfiguration,
  updateIndexingConfiguration,
} from '../api/indexing'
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
import { formatDate } from './indexingFormat'

const EMPTY_FORM = {
  name: '',
  description: '',
  chunking_strategy: 'FIXED_SIZE',
  chunk_size: '200',
  chunk_overlap: '40',
  is_default: false,
}

function configurationPayload(form, includeDefault) {
  return {
    name: form.name.trim(),
    description: form.description.trim() || null,
    chunking_strategy: form.chunking_strategy,
    chunk_size: Number(form.chunk_size),
    chunk_overlap: Number(form.chunk_overlap),
    embedding_model: 'sentence-transformers/all-MiniLM-L6-v2',
    embedding_dimensions: 384,
    preprocessing_version: 'infera-clean-v1',
    ...(includeDefault ? { is_default: form.is_default } : {}),
  }
}

function ConfigurationForm({ form, setForm, editing, saving, onSave, onClose, error }) {
  const chunkSize = Number(form.chunk_size)
  const overlap = Number(form.chunk_overlap)
  const validation =
    !Number.isInteger(chunkSize) || chunkSize < 1 || chunkSize > 254
      ? 'Chunk size must be from 1 to 254 content tokens.'
      : !Number.isInteger(overlap) || overlap < 0 || overlap >= chunkSize
        ? 'Overlap must be non-negative and smaller than chunk size.'
        : ''
  return (
    <form className="modal-form" onSubmit={(event) => { event.preventDefault(); void onSave() }}>
      <Input
        autoFocus
        label="Configuration name"
        maxLength={120}
        onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
        required
        value={form.name}
      />
      <div className="field">
        <label htmlFor="indexing-config-description">Description</label>
        <textarea
          className="text-input indexing-textarea"
          id="indexing-config-description"
          maxLength={1000}
          onChange={(event) => setForm((current) => ({ ...current, description: event.target.value }))}
          rows={3}
          value={form.description}
        />
      </div>
      <Select
        label="Chunking strategy"
        title="Fixed size uses token windows. Recursive prefers paragraph, line, sentence, and word boundaries."
        value={form.chunking_strategy}
        onChange={(event) => setForm((current) => ({ ...current, chunking_strategy: event.target.value }))}
      >
        <option value="FIXED_SIZE">Fixed size</option>
        <option value="RECURSIVE">Recursive</option>
      </Select>
      <div className="indexing-form-columns">
        <Input
          label="Chunk size (tokens)"
          max={254}
          min={1}
          onChange={(event) => setForm((current) => ({ ...current, chunk_size: event.target.value }))}
          title="Maximum 254 content tokens: 256 total input tokens minus model special tokens."
          type="number"
          value={form.chunk_size}
        />
        <Input
          label="Overlap (tokens)"
          max={253}
          min={0}
          onChange={(event) => setForm((current) => ({ ...current, chunk_overlap: event.target.value }))}
          title="Tokens repeated between adjacent chunks; must remain below chunk size."
          type="number"
          value={form.chunk_overlap}
        />
      </div>
      <p className="field-message">
        Backend tokenizer validation enforces the effective 256-token model input
        limit, including special tokens. The model accepts at most 254 content
        tokens with its current tokenizer.
      </p>
      <div className="indexing-readonly-model">
        <span>Embedding model</span><strong>sentence-transformers/all-MiniLM-L6-v2 · 384 dimensions</strong>
        <small>Model and dimensions are fixed for this phase.</small>
      </div>
      {!editing ? (
        <label
          className="indexing-checkbox"
          title="New runs that omit a configuration use this organization default. Previously completed runs retain their original snapshots."
        >
          <input
            checked={form.is_default}
            onChange={(event) => setForm((current) => ({ ...current, is_default: event.target.checked }))}
            type="checkbox"
          />
          <span>Set as organization default</span>
        </label>
      ) : null}
      {error ? <ErrorState title="Configuration could not be saved" message={error} /> : null}
      {validation ? <p className="field-message field-message-error">{validation}</p> : null}
      <div className="modal-form-actions">
        <Button onClick={onClose} variant="secondary">Cancel</Button>
        <Button disabled={Boolean(validation)} loading={saving} type="submit">
          {editing ? 'Save changes' : 'Create configuration'}
        </Button>
      </div>
    </form>
  )
}

export default function IndexingConfigurationsPage() {
  const { activeOrganization } = useWorkspace()
  const organizationId = activeOrganization?.id
  const notify = useToast()
  const [configurations, setConfigurations] = useState([])
  const [loadedOrganizationId, setLoadedOrganizationId] = useState('')
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState(null)
  const [editorOpen, setEditorOpen] = useState(false)
  const [editing, setEditing] = useState(null)
  const [form, setForm] = useState(EMPTY_FORM)
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')
  const [detail, setDetail] = useState(null)
  const [detailOrganizationId, setDetailOrganizationId] = useState('')
  const [settingDefault, setSettingDefault] = useState('')
  const requestNumber = useRef(0)
  const loadedOrganizationRef = useRef('')

  const load = useCallback(async () => {
    if (!organizationId) return
    const requestId = ++requestNumber.current
    if (loadedOrganizationRef.current !== organizationId) setLoading(true)
    else setRefreshing(true)
    setError(null)
    try {
      const result = await listIndexingConfigurations(organizationId)
      if (requestId !== requestNumber.current) return
      setConfigurations(result)
      setLoadedOrganizationId(organizationId)
      loadedOrganizationRef.current = organizationId
    } catch (loadError) {
      if (requestId === requestNumber.current) setError(loadError)
    } finally {
      if (requestId === requestNumber.current) {
        setLoading(false)
        setRefreshing(false)
      }
    }
  }, [organizationId])

  useEffect(() => {
    requestNumber.current += 1
    setConfigurations([])
    setLoadedOrganizationId('')
    loadedOrganizationRef.current = ''
    setDetail(null)
    setDetailOrganizationId('')
    setEditorOpen(false)
    void load()
  }, [organizationId, load])

  function openCreate() {
    setEditing(null)
    setForm({ ...EMPTY_FORM })
    setFormError('')
    setEditorOpen(true)
  }

  function openEdit(configuration) {
    setEditing(configuration)
    setForm({
      name: configuration.name,
      description: configuration.description || '',
      chunking_strategy: configuration.chunking_strategy,
      chunk_size: String(configuration.chunk_size),
      chunk_overlap: String(configuration.chunk_overlap),
      is_default: false,
    })
    setFormError('')
    setEditorOpen(true)
  }

  async function saveConfiguration() {
    setSaving(true)
    setFormError('')
    try {
      const payload = configurationPayload(form, !editing)
      const saved = editing
        ? await updateIndexingConfiguration(organizationId, editing.id, payload)
        : await createIndexingConfiguration(organizationId, payload)
      notify(editing ? 'Configuration updated.' : 'Configuration created.')
      setEditorOpen(false)
      setEditing(null)
      setDetail(saved)
      setDetailOrganizationId(organizationId)
      await load()
    } catch (saveError) {
      setFormError(saveError.message)
    } finally {
      setSaving(false)
    }
  }

  async function makeDefault(configuration) {
    setSettingDefault(configuration.id)
    try {
      const saved = await setDefaultIndexingConfiguration(organizationId, configuration.id)
      notify(`${saved.name} is now the default configuration.`)
      await load()
    } catch (defaultError) {
      notify(defaultError.message, 'error')
    } finally {
      setSettingDefault('')
    }
  }

  async function showDetails(configuration) {
    try {
      setDetail(await getIndexingConfiguration(organizationId, configuration.id))
      setDetailOrganizationId(organizationId)
    } catch (detailError) {
      notify(detailError.message, 'error')
    }
  }

  const scoped = loadedOrganizationId === organizationId
  const visibleConfigurations = scoped ? configurations : []

  return (
    <div className="page-stack indexing-page">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Knowledge operations</span>
          <h2>Indexing configurations</h2>
          <p>Manage organization-scoped chunking settings and the default indexing profile.</p>
        </div>
        <div className="page-heading-actions">
          <Button disabled={loading} loading={refreshing} onClick={() => void load()} variant="secondary">
            <RefreshCw aria-hidden="true" size={15} /> Refresh
          </Button>
          <Button onClick={openCreate}><Plus aria-hidden="true" size={15} /> New configuration</Button>
        </div>
      </section>

      <Card className="indexing-info-card">
        <Info aria-hidden="true" size={18} />
        <p>
          Configuration edits apply to future runs only. Every run keeps its
          immutable configuration snapshot. Changing the default can make
          existing document versions incompatible; reindex those versions to
          make them ready under the new default.
        </p>
      </Card>

      <Card className="indexing-card">
        {loading && !scoped ? (
          <div className="indexing-skeleton-list">{[1, 2, 3].map((item) => <Skeleton height="62px" key={item} />)}</div>
        ) : error ? (
          <ErrorState title="Configurations unavailable" message={error.message} onRetry={() => void load()} />
        ) : visibleConfigurations.length ? (
          <Table className="indexing-table-wrap">
            <thead><tr><th>Configuration</th><th>Strategy</th><th>Chunk size</th><th>Overlap</th><th>Embedding</th><th>Updated</th><th>Default</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {visibleConfigurations.map((configuration) => (
                <tr key={configuration.id}>
                  <td className="indexing-document-cell">
                    <button className="indexing-table-link" onClick={() => void showDetails(configuration)} type="button">{configuration.name}</button>
                    <small>{configuration.description || 'No description'}</small>
                  </td>
                  <td><Badge variant="purple">{configuration.chunking_strategy.replace('_', ' ')}</Badge></td>
                  <td>{configuration.chunk_size} tokens</td>
                  <td>{configuration.chunk_overlap} tokens</td>
                  <td><span className="indexing-model-name">{configuration.embedding_model}</span><small>{configuration.embedding_dimensions} dimensions</small></td>
                  <td>{formatDate(configuration.updated_at)}</td>
                  <td>{configuration.is_default ? <Badge variant="success"><Check size={12} /> Default</Badge> : '—'}</td>
                  <td>
                    <div className="table-action-row">
                      <button aria-label={`Edit ${configuration.name}`} className="icon-button" onClick={() => openEdit(configuration)} title="Edit" type="button"><Edit3 size={15} /></button>
                      {!configuration.is_default ? (
                        <Button loading={settingDefault === configuration.id} onClick={() => void makeDefault(configuration)} size="small" variant="secondary">Set default</Button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : (
          <EmptyState icon={Settings2} title="No configurations found" message="A default configuration is usually initialized when an organization is created. Create one to begin indexing." action={<Button onClick={openCreate} size="small"><Plus size={14} /> Create configuration</Button>} />
        )}
      </Card>

      <Modal
        open={editorOpen}
        title={editing ? 'Edit indexing configuration' : 'Create indexing configuration'}
        description="Settings are captured in a run snapshot and do not rewrite historical results."
        onClose={() => { if (!saving) setEditorOpen(false) }}
      >
        <ConfigurationForm
          editing={Boolean(editing)}
          error={formError}
          form={form}
          onClose={() => setEditorOpen(false)}
          onSave={saveConfiguration}
          saving={saving}
          setForm={setForm}
        />
      </Modal>

      <Modal
        open={Boolean(detail && detailOrganizationId === organizationId)}
        title={detailOrganizationId === organizationId ? detail?.name || 'Configuration details' : 'Configuration details'}
        description={detailOrganizationId === organizationId ? detail?.description || 'No description provided.' : undefined}
        onClose={() => setDetail(null)}
      >
        {detail && detailOrganizationId === organizationId ? (
          <dl className="indexing-detail-list">
            <div><dt>Strategy</dt><dd>{detail.chunking_strategy}</dd></div>
            <div><dt>Chunk size / overlap</dt><dd>{detail.chunk_size} / {detail.chunk_overlap} tokens</dd></div>
            <div><dt>Embedding model</dt><dd>{detail.embedding_model} · {detail.embedding_dimensions} dimensions</dd></div>
            <div><dt>Preprocessing</dt><dd>{detail.preprocessing_version}</dd></div>
            <div><dt>Default configuration</dt><dd>{detail.is_default ? 'Yes' : 'No'}</dd></div>
            <div><dt>Created</dt><dd>{formatDate(detail.created_at)}</dd></div>
            <div><dt>Last updated</dt><dd>{formatDate(detail.updated_at)}</dd></div>
            <div><dt>Configuration ID</dt><dd className="indexing-mono">{detail.id}</dd></div>
          </dl>
        ) : null}
      </Modal>
    </div>
  )
}
