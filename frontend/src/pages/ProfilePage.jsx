import { useState } from 'react'
import { Check, Copy, ShieldCheck, UserRound } from 'lucide-react'
import { apiRequest } from '../api/client'
import {
  Avatar,
  Badge,
  Button,
  Card,
  Input,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useAuth } from '../auth/AuthContext'
import { useWorkspace } from '../workspace/useWorkspace'

export default function ProfilePage() {
  const { session, user } = useAuth()
  const { profile, role, updateProfile } = useWorkspace()
  const notify = useToast()
  const [displayName, setDisplayName] = useState(profile?.display_name || '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const email = session?.user?.email || user?.email || '—'
  const hasChanges = displayName.trim() !== profile?.display_name

  async function handleSubmit(event) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      const updated = await apiRequest('/profiles/me', {
        method: 'PATCH',
        body: JSON.stringify({ display_name: displayName.trim() }),
      })
      updateProfile(updated)
      setDisplayName(updated.display_name)
      notify('Profile updated.')
    } catch (updateError) {
      setError(updateError.message)
    } finally {
      setSaving(false)
    }
  }

  async function copyProfileId() {
    try {
      await navigator.clipboard.writeText(profile.id)
      notify('Profile ID copied.')
    } catch {
      notify('Could not access the clipboard. Select the ID to copy it.', 'error')
    }
  }

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Personal account</span>
          <h2>My Profile</h2>
          <p>Manage the profile associated with your Infera account.</p>
        </div>
      </section>

      <div className="profile-layout-grid">
        <Card className="profile-card profile-summary-card">
          <div className="profile-hero">
            <Avatar
              className="profile-large-avatar"
              email={email}
              name={profile?.display_name}
              size="large"
            />
            <div>
              <h3>{profile?.display_name || 'Your profile'}</h3>
              <p>{email}</p>
            </div>
          </div>
          <div className="profile-role">
            <span className="profile-role-icon">
              <ShieldCheck aria-hidden="true" size={17} />
            </span>
            <div>
              <span>Role in current organization</span>
              <strong>
                {role === 'ADMIN'
                  ? 'Administrator'
                  : role === 'MEMBER'
                    ? 'Member'
                    : 'Verifying access'}
              </strong>
            </div>
            {role ? (
              <Badge variant={role === 'ADMIN' ? 'purple' : 'neutral'}>
                {role}
              </Badge>
            ) : null}
          </div>
          <div className="profile-id">
            <span>Profile ID</span>
            <code>{profile?.id}</code>
            <Button
              aria-label="Copy profile ID"
              onClick={copyProfileId}
              size="small"
              variant="secondary"
            >
              <Copy aria-hidden="true" size={14} />
              Copy ID
            </Button>
          </div>
          <p className="profile-id-help">
            Share this ID with an organization administrator if they need to add
            you to another organization.
          </p>
        </Card>

        <Card className="profile-edit-card">
          <div className="settings-card-heading">
            <span className="settings-icon">
              <UserRound aria-hidden="true" size={19} />
            </span>
            <div>
              <h3>Profile information</h3>
              <p>Your display name is shown to organization members.</p>
            </div>
          </div>
          {error ? (
            <div className="form-alert form-alert-error" role="alert">
              {error}
            </div>
          ) : null}
          <form className="settings-form" onSubmit={handleSubmit}>
            <Input
              autoComplete="name"
              label="Display name"
              maxLength={255}
              onChange={(event) => setDisplayName(event.target.value)}
              required
              value={displayName}
            />
            <Input
              autoComplete="email"
              disabled
              hint="Email is managed by Supabase Auth."
              label="Email address"
              type="email"
              value={email}
            />
            <div className="settings-actions">
              <Button
                disabled={!hasChanges}
                loading={saving}
                type="submit"
              >
                <Check aria-hidden="true" size={16} />
                Save profile
              </Button>
            </div>
          </form>
        </Card>
      </div>
    </div>
  )
}
