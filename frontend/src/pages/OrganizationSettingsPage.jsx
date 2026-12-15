import { useEffect, useState } from 'react'
import { Building2, Save } from 'lucide-react'
import { apiRequest } from '../api/client'
import { Badge, Button, Card, ErrorState, Input, Spinner } from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'

export default function OrganizationSettingsPage() {
  const {
    activeOrganization,
    role,
    updateOrganization,
  } = useWorkspace()
  const notify = useToast()
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [loadResult, setLoadResult] = useState({
    organizationId: '',
    attempt: -1,
    data: null,
    error: null,
  })
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [saving, setSaving] = useState(false)
  const [formError, setFormError] = useState('')

  useEffect(() => {
    let active = true
    apiRequest(`/organizations/${activeOrganization.id}`)
      .then((result) => {
        if (!active) {
          return
        }
        setLoadResult({
          organizationId: activeOrganization.id,
          attempt: loadAttempt,
          data: result,
          error: null,
        })
        setName(result.name)
        setSlug(result.slug)
      })
      .catch((error) => {
        if (active) {
          setLoadResult({
            organizationId: activeOrganization.id,
            attempt: loadAttempt,
            data: null,
            error,
          })
        }
      })
    return () => {
      active = false
    }
  }, [activeOrganization.id, loadAttempt])

  const resultIsCurrent =
    loadResult.organizationId === activeOrganization.id &&
    loadResult.attempt === loadAttempt
  const loading = !resultIsCurrent
  const organization = resultIsCurrent ? loadResult.data : null
  const loadError = resultIsCurrent ? loadResult.error : null

  async function handleSubmit(event) {
    event.preventDefault()
    setSaving(true)
    setFormError('')
    try {
      const updated = await apiRequest(
        `/organizations/${activeOrganization.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ name: name.trim(), slug: slug.trim() }),
        },
      )
      setLoadResult({
        organizationId: activeOrganization.id,
        attempt: loadAttempt,
        data: updated,
        error: null,
      })
      setName(updated.name)
      setSlug(updated.slug)
      updateOrganization(updated)
      notify('Organization settings saved.')
    } catch (error) {
      setFormError(error.message)
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="page-loading">
        <Spinner label="Loading organization settings" />
      </div>
    )
  }
  if (loadError || !organization) {
    return (
      <div className="page-stack">
        <section className="page-heading">
          <div>
            <span className="eyebrow">Workspace configuration</span>
            <h2>Organization Settings</h2>
          </div>
        </section>
        <ErrorState
          message={loadError?.message || 'Organization details are unavailable.'}
          onRetry={() => setLoadAttempt((attempt) => attempt + 1)}
          title="Could not load organization"
        />
      </div>
    )
  }

  const canEdit = role === 'ADMIN'
  const hasChanges = name.trim() !== organization.name || slug.trim() !== organization.slug

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Workspace configuration</span>
          <h2>Organization Settings</h2>
          <p>Review details and manage your organization identity.</p>
        </div>
        <Badge variant={canEdit ? 'purple' : 'neutral'}>
          {canEdit ? 'Administrator access' : 'Read only'}
        </Badge>
      </section>

      <Card className="settings-card">
        <div className="settings-card-heading">
          <span className="settings-icon">
            <Building2 aria-hidden="true" size={19} />
          </span>
          <div>
            <h3>Organization details</h3>
            <p>These details are visible to members of this organization.</p>
          </div>
        </div>
        {formError ? (
          <div className="form-alert form-alert-error" role="alert">
            {formError}
          </div>
        ) : null}
        {role === null ? (
          <div className="form-alert form-alert-warning" role="status">
            Your organization role is still being verified. Editing is unavailable.
          </div>
        ) : null}
        <form className="settings-form" onSubmit={handleSubmit}>
          <Input
            autoComplete="organization"
            disabled={!canEdit}
            label="Organization name"
            maxLength={255}
            onChange={(event) => setName(event.target.value)}
            required
            value={name}
          />
          <Input
            autoComplete="off"
            disabled={!canEdit}
            hint="Lowercase letters, numbers, and hyphens."
            label="Organization URL slug"
            maxLength={100}
            onChange={(event) => setSlug(event.target.value.toLowerCase())}
            pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
            required
            value={slug}
          />
          <div className="settings-readonly-grid">
            <div>
              <span>Organization ID</span>
              <code className="inline-code">{organization.id}</code>
            </div>
            <div>
              <span>Created</span>
              <strong>
                {organization.created_at
                  ? new Intl.DateTimeFormat(undefined, {
                      dateStyle: 'long',
                    }).format(new Date(organization.created_at))
                  : '—'}
              </strong>
            </div>
          </div>
          {canEdit ? (
            <div className="settings-actions">
              <Button
                disabled={!hasChanges}
                loading={saving}
                type="submit"
              >
                <Save aria-hidden="true" size={16} />
                Save changes
              </Button>
            </div>
          ) : (
            <p className="settings-readonly-note">
              Only organization administrators can update these details.
            </p>
          )}
        </form>
      </Card>
    </div>
  )
}
