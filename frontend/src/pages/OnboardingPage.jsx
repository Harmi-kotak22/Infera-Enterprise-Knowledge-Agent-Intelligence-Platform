import { useEffect, useState } from 'react'
import { ArrowRight, Building2, Network } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Button, Card, Input } from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'

function slugFromName(value) {
  return value
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
    .slice(0, 100)
}

export default function OnboardingPage() {
  const { user, signOut } = useAuth()
  const { loading, error, organizations, profile, addOrganization, refreshWorkspace } =
    useWorkspace()
  const navigate = useNavigate()
  const notify = useToast()
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [slugEdited, setSlugEdited] = useState(false)
  const [busy, setBusy] = useState(false)
  const [formError, setFormError] = useState('')

  useEffect(() => {
    if (!loading && !error && organizations.length > 0) {
      navigate('/overview', { replace: true })
    }
  }, [error, loading, navigate, organizations.length])

  function updateName(value) {
    setName(value)
    if (!slugEdited) {
      setSlug(slugFromName(value))
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setFormError('')
    setBusy(true)
    try {
      const organization = await apiRequest('/organizations', {
        method: 'POST',
        body: JSON.stringify({ name: name.trim(), slug: slug.trim() }),
      })
      addOrganization(organization)
      notify(`${organization.name} is ready to use.`)
      navigate('/overview', { replace: true })
    } catch (createError) {
      setFormError(createError.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleSignOut() {
    try {
      await signOut()
      navigate('/login', { replace: true })
    } catch (signOutError) {
      notify(signOutError.message, 'error')
    }
  }

  if (loading) {
    return (
      <main className="onboarding-screen">
        <span className="spinner" role="status" aria-label="Loading workspace" />
      </main>
    )
  }
  if (error) {
    return (
      <main className="onboarding-screen">
        <Card className="onboarding-card">
          <div className="onboarding-header">
            <span className="brand-mark">
              <Network aria-hidden="true" size={20} />
            </span>
            <span>infera</span>
          </div>
          <h1>We couldn’t load your account</h1>
          <p>{error.message}</p>
          <div className="onboarding-actions">
            <Button onClick={refreshWorkspace} variant="secondary">
              Try again
            </Button>
            <Button onClick={handleSignOut} variant="ghost">
              Sign out
            </Button>
          </div>
        </Card>
      </main>
    )
  }

  return (
    <main className="onboarding-screen">
      <header className="onboarding-topbar">
        <Link aria-label="Infera home" className="brand-lockup" to="/onboarding">
          <span className="brand-mark">
            <Network aria-hidden="true" size={19} />
          </span>
          <span>infera</span>
        </Link>
        <button className="text-button" onClick={handleSignOut} type="button">
          Sign out
        </button>
      </header>
      <div className="onboarding-content">
        <div className="onboarding-icon">
          <Building2 aria-hidden="true" size={22} />
        </div>
        <span className="eyebrow">Your workspace starts here</span>
        <h1>Create your organization</h1>
        <p className="onboarding-lead">
          {profile?.display_name || user?.email
            ? `Welcome${profile?.display_name ? `, ${profile.display_name}` : ''}. Set up an organization to bring your team together.`
            : 'Set up an organization to bring your team together.'}
        </p>
        <Card className="onboarding-card">
          <form className="onboarding-form" onSubmit={handleSubmit}>
            {formError ? (
              <div className="form-alert form-alert-error" role="alert">
                {formError}
              </div>
            ) : null}
            <Input
              autoComplete="organization"
              label="Organization name"
              maxLength={255}
              onChange={(event) => updateName(event.target.value)}
              placeholder="Acme, Inc."
              required
              value={name}
            />
            <Input
              autoComplete="off"
              hint="Lowercase letters, numbers, and hyphens."
              label="Organization URL"
              maxLength={100}
              onChange={(event) => {
                setSlugEdited(true)
                setSlug(event.target.value.toLowerCase())
              }}
              pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
              placeholder="acme"
              required
              value={slug}
            />
            <Button className="onboarding-submit" loading={busy} type="submit">
              Create organization
              {!busy ? <ArrowRight aria-hidden="true" size={17} /> : null}
            </Button>
          </form>
          <p className="onboarding-footnote">
            You’ll be the organization administrator. You can invite existing
            Infera users from Team Members later.
          </p>
        </Card>
      </div>
      <p className="onboarding-copyright">© {new Date().getFullYear()} Infera</p>
    </main>
  )
}
