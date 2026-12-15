import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Building2,
  CheckCircle2,
  Clock3,
  LogOut,
  Network,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Button, Card, Input, Spinner, Badge } from '../components/ui'
import { useToast } from '../components/useToast'
import EmailVerificationPending from '../auth/EmailVerificationPending'
import { useWorkspace } from '../workspace/useWorkspace'

const draftKey = 'infera.organizationRegistrationDraft'
const draftLifetime = 24 * 60 * 60 * 1000

function readDraft() {
  const stored = window.localStorage.getItem(draftKey)
  if (!stored) {
    return null
  }
  try {
    const draft = JSON.parse(stored)
    if (!draft.savedAt || Date.now() - draft.savedAt > draftLifetime) {
      window.localStorage.removeItem(draftKey)
      return null
    }
    return draft
  } catch {
    window.localStorage.removeItem(draftKey)
    return null
  }
}

function persistDraft(draft) {
  window.localStorage.setItem(
    draftKey,
    JSON.stringify({ ...draft, savedAt: Date.now() }),
  )
}

function clearDraft() {
  window.localStorage.removeItem(draftKey)
}

function BrandHeader({ onSignOut, signedIn }) {
  return (
    <header className="onboarding-topbar registration-topbar">
      <Link aria-label="Infera home" className="brand-lockup" to="/">
        <span className="brand-mark">
          <Network aria-hidden="true" size={19} />
        </span>
        <span>infera</span>
      </Link>
      {signedIn ? (
        <Button onClick={onSignOut} size="small" variant="ghost">
          <LogOut aria-hidden="true" size={15} />
          Sign out
        </Button>
      ) : (
        <Link className="text-button" to="/login">
          Sign in
        </Link>
      )}
    </header>
  )
}

function RegistrationFields({
  values,
  onChange,
  includeAccount,
  email,
  displayName,
}) {
  return (
    <>
      {includeAccount ? (
        <>
          <Input
            autoComplete="name"
            label="Full name"
            maxLength={255}
            onChange={(event) => onChange('fullName', event.target.value)}
            required
            value={values.fullName}
          />
          <Input
            autoComplete="email"
            label="Work email"
            onChange={(event) => onChange('email', event.target.value)}
            required
            type="email"
            value={values.email}
          />
          <Input
            autoComplete="new-password"
            label="Password"
            minLength={8}
            onChange={(event) => onChange('password', event.target.value)}
            required
            type="password"
            value={values.password}
          />
          <Input
            autoComplete="new-password"
            error={values.confirmPassword && values.password !== values.confirmPassword
              ? 'Passwords do not match.'
              : ''}
            label="Confirm password"
            minLength={8}
            onChange={(event) => onChange('confirmPassword', event.target.value)}
            required
            type="password"
            value={values.confirmPassword}
          />
        </>
      ) : (
        <div className="registration-account-summary">
          <span>Applicant</span>
          <strong>{displayName || email}</strong>
          <small>{email}</small>
        </div>
      )}
      <Input
        autoComplete="organization"
        label="Organization name"
        maxLength={255}
        onChange={(event) => onChange('organizationName', event.target.value)}
        placeholder="Acme, Inc."
        required
        value={values.organizationName}
      />
      <Input
        autoComplete="url"
        hint="Enter your company domain without https://"
        label="Organization domain"
        maxLength={253}
        onChange={(event) => onChange('organizationDomain', event.target.value)}
        placeholder="acme.com"
        required
        value={values.organizationDomain}
      />
      <Input
        autoComplete="url"
        label="Organization website (optional)"
        onChange={(event) => onChange('organizationWebsite', event.target.value)}
        placeholder="https://acme.com"
        type="url"
        value={values.organizationWebsite}
      />
    </>
  )
}

export default function OrganizationRegistrationPage() {
  const { session, user, signUp, signOut } = useAuth()
  const {
    profile,
    loading: workspaceLoading,
    error: workspaceError,
    capabilities,
    registrationRequests,
    verificationRequired,
    refreshWorkspace,
    selectOrganization,
  } = useWorkspace()
  const navigate = useNavigate()
  const notify = useToast()
  const [values, setValues] = useState(() => {
    const draft = readDraft()
    return {
      fullName: draft?.fullName || '',
      email: draft?.email || '',
      password: '',
      confirmPassword: '',
      organizationName: draft?.organizationName || '',
      organizationDomain: draft?.organizationDomain || '',
      organizationWebsite: draft?.organizationWebsite || '',
    }
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirmationPending, setConfirmationPending] = useState(
    () => Boolean(readDraft()?.submitAfterAuthentication),
  )
  const [showNewRequest, setShowNewRequest] = useState(false)
  const autoSubmitUser = useRef('')
  const signedIn = Boolean(session)
  const currentRequest = registrationRequests[0] || null

  const submitRequest = useCallback(
    async (draft) => {
      setBusy(true)
      setError('')
      try {
        await apiRequest('/organization-registrations', {
          method: 'POST',
          body: JSON.stringify({
            organization_name: draft.organizationName.trim(),
            organization_domain: draft.organizationDomain.trim(),
            organization_website: draft.organizationWebsite.trim() || null,
          }),
        })
        clearDraft()
        setShowNewRequest(false)
        notify('Organization registration submitted for review.')
        await refreshWorkspace()
      } catch (requestError) {
        setError(
          requestError.status === 403
            ? 'Verify your email address, then refresh this page to submit the request.'
            : requestError.message,
        )
        if (requestError.status === 409) {
          await refreshWorkspace()
        }
      } finally {
        setBusy(false)
      }
    },
    [notify, refreshWorkspace],
  )

  useEffect(() => {
    if (!session || workspaceLoading || verificationRequired) {
      return
    }
    const draft = readDraft()
    if (!draft?.submitAfterAuthentication) {
      return
    }
    if (registrationRequests.some((request) => request.status === 'PENDING')) {
      clearDraft()
      return
    }
    if (autoSubmitUser.current === user?.id) {
      return
    }
    autoSubmitUser.current = user?.id || ''
    void submitRequest(draft)
  }, [
    registrationRequests,
    session,
    submitRequest,
    user?.id,
    verificationRequired,
    workspaceLoading,
  ])

  function updateValue(key, value) {
    setValues((current) => ({ ...current, [key]: value }))
    setError('')
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    const draft = {
      fullName: values.fullName.trim(),
      email: values.email.trim(),
      organizationName: values.organizationName.trim(),
      organizationDomain: values.organizationDomain.trim(),
      organizationWebsite: values.organizationWebsite.trim(),
    }

    if (!draft.organizationName || !draft.organizationDomain) {
      setError('Enter your organization name and domain.')
      return
    }

    if (signedIn) {
      if (verificationRequired) {
        return
      }
      await submitRequest(draft)
      return
    }
    if (values.password !== values.confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    persistDraft({ ...draft, submitAfterAuthentication: true })
    setBusy(true)
    try {
      const emailRedirectTo = `${window.location.origin}/register-organization`
      const result = await signUp(
        draft.email,
        values.password,
        draft.fullName,
        emailRedirectTo,
      )
      if (result.session) {
        const status = await apiRequest('/auth/status')
        if (!status.email_verified) {
          await signOut()
          setConfirmationPending(true)
        } else {
          setConfirmationPending(false)
        }
      } else {
        setConfirmationPending(true)
      }
    } catch (signupError) {
      setError(signupError.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleSignOut() {
    try {
      await signOut()
      navigate('/', { replace: true })
    } catch (signoutError) {
      notify(signoutError.message, 'error')
    }
  }

  function continueToApprovedOrganization() {
    const approvedId = currentRequest?.approved_organization_id
    const membership = capabilities.organizations.find(
      (item) => item.id === approvedId,
    )
    if (!membership) {
      setError('Approval is recorded, but the active organization membership is not available yet.')
      return
    }
    selectOrganization(approvedId)
    navigate('/overview', { replace: true })
  }

  if (signedIn && workspaceLoading) {
    return (
      <main className="registration-screen">
        <BrandHeader onSignOut={handleSignOut} signedIn />
        <div className="page-loading">
          <Spinner label="Checking your registration status" />
        </div>
      </main>
    )
  }

  if (signedIn && workspaceError) {
    return (
      <main className="registration-screen">
        <BrandHeader onSignOut={handleSignOut} signedIn />
        <div className="registration-content">
          <Card className="registration-card">
            <h1>We couldn’t load your registration</h1>
            <p>{workspaceError.message}</p>
            <Button onClick={refreshWorkspace} variant="secondary">
              Try again
            </Button>
          </Card>
        </div>
      </main>
    )
  }

  if (signedIn && verificationRequired) {
    return (
      <main className="registration-screen">
        <BrandHeader onSignOut={handleSignOut} signedIn />
        <div className="registration-content">
          <EmailVerificationPending
            email={user?.email || ''}
            emailRedirectTo={`${window.location.origin}/register-organization`}
            onVerifiedEmail={refreshWorkspace}
          />
        </div>
      </main>
    )
  }

  const requestIsApproved = currentRequest?.status === 'APPROVED'
  const approvedMembership = requestIsApproved
    ? capabilities.organizations.find(
        (item) => item.id === currentRequest.approved_organization_id,
      )
    : null

  return (
    <main className="registration-screen">
      <BrandHeader onSignOut={handleSignOut} signedIn={signedIn} />
      <div className="registration-content">
        <span className="registration-icon">
          {requestIsApproved ? (
            <CheckCircle2 aria-hidden="true" size={22} />
          ) : currentRequest?.status === 'PENDING' ? (
            <Clock3 aria-hidden="true" size={22} />
          ) : currentRequest?.status === 'REJECTED' ? (
            <ShieldAlert aria-hidden="true" size={22} />
          ) : (
            <Building2 aria-hidden="true" size={22} />
          )}
        </span>
        <span className="eyebrow">
          {signedIn ? 'Organization registration' : 'Create your organization account'}
        </span>
        <h1>
          {requestIsApproved
            ? 'Your organization is approved'
            : currentRequest?.status === 'PENDING'
              ? 'Your request is under review'
              : currentRequest?.status === 'REJECTED' && !showNewRequest
                ? 'Registration decision'
                : signedIn
                  ? 'Submit an organization request'
                  : 'Register an organization'}
        </h1>

        {requestIsApproved ? (
          <Card className="registration-card registration-status-card">
            <Badge variant="success">Approved</Badge>
            <dl className="request-details">
              <div>
                <dt>Organization</dt>
                <dd>{currentRequest.organization_name}</dd>
              </div>
              <div>
                <dt>Domain</dt>
                <dd>{currentRequest.organization_domain}</dd>
              </div>
              <div>
                <dt>Submitted</dt>
                <dd>
                  {new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(
                    new Date(currentRequest.created_at),
                  )}
                </dd>
              </div>
              <div>
                <dt>Workspace role</dt>
                <dd>
                  {approvedMembership
                    ? approvedMembership.role === 'ADMIN'
                      ? 'Administrator'
                      : 'Member'
                    : 'Checking membership…'}
                </dd>
              </div>
            </dl>
            {error ? <div className="form-alert form-alert-error">{error}</div> : null}
            {approvedMembership ? (
              <Button onClick={continueToApprovedOrganization}>
                Continue to workspace <ArrowRight aria-hidden="true" size={16} />
              </Button>
            ) : (
              <Button onClick={refreshWorkspace} variant="secondary">
                Refresh membership
              </Button>
            )}
          </Card>
        ) : currentRequest?.status === 'PENDING' ? (
          <Card className="registration-card registration-status-card">
            <Badge variant="warning">Pending approval</Badge>
            <p className="registration-lead">
              Your request has been submitted. An administrator will review the
              organization details before workspace access is granted.
            </p>
            <dl className="request-details">
              <div>
                <dt>Organization</dt>
                <dd>{currentRequest.organization_name}</dd>
              </div>
              <div>
                <dt>Domain</dt>
                <dd>{currentRequest.organization_domain}</dd>
              </div>
              <div>
                <dt>Website</dt>
                <dd>{currentRequest.organization_website || 'Not provided'}</dd>
              </div>
              <div>
                <dt>Submitted</dt>
                <dd>
                  {new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(
                    new Date(currentRequest.created_at),
                  )}
                </dd>
              </div>
            </dl>
            <div className="registration-actions">
              <Button loading={busy} onClick={refreshWorkspace} variant="secondary">
                <RefreshCw aria-hidden="true" size={15} /> Refresh status
              </Button>
              <Button onClick={handleSignOut} variant="ghost">
                Sign out
              </Button>
            </div>
          </Card>
        ) : currentRequest?.status === 'REJECTED' && !showNewRequest ? (
          <Card className="registration-card registration-status-card">
            <Badge variant="danger">Rejected</Badge>
            <p className="registration-lead">
              This organization registration was not approved.
            </p>
            {currentRequest.rejection_reason ? (
              <div className="rejection-reason">
                <strong>Review note</strong>
                <p>{currentRequest.rejection_reason}</p>
              </div>
            ) : null}
            {error ? <div className="form-alert form-alert-error">{error}</div> : null}
            <div className="registration-actions">
              <Button onClick={() => setShowNewRequest(true)}>
                Submit a new request
              </Button>
              <Button onClick={handleSignOut} variant="ghost">
                Sign out
              </Button>
            </div>
          </Card>
        ) : (
          <Card className="registration-card">
            {confirmationPending && !signedIn ? (
              <>
                <EmailVerificationPending
                  email={values.email}
                  emailRedirectTo={`${window.location.origin}/register-organization`}
                />
                <p className="registration-footnote">
                  Your registration details are saved temporarily in this browser;
                  your password is never stored.
                </p>
              </>
            ) : (
              <>
                <p className="registration-lead">
                  {signedIn
                    ? `Submit a request for ${profile?.display_name || user?.email}. Organization access is granted only after approval.`
                    : 'Create your account, verify your work email, and submit your organization for review.'}
                </p>
                {error ? (
                  <div className="form-alert form-alert-error" role="alert">{error}</div>
                ) : null}
                {signedIn && registrationRequests.length > 0 ? (
                  <div className="form-alert form-alert-warning" role="status">
                    Your previous request was rejected. The backend permits a new
                    request after review.
                  </div>
                ) : null}
                <form className="registration-form" onSubmit={handleSubmit}>
                  <RegistrationFields
                    displayName={profile?.display_name || user?.email}
                    email={user?.email || ''}
                    includeAccount={!signedIn}
                    onChange={updateValue}
                    values={values}
                  />
                  <Button
                    className="registration-submit"
                    disabled={
                      !signedIn &&
                      values.confirmPassword.length > 0 &&
                      values.password !== values.confirmPassword
                    }
                    loading={busy}
                    type="submit"
                  >
                    {signedIn ? 'Submit registration request' : 'Create account and continue'}
                    {!busy ? <ArrowRight aria-hidden="true" size={16} /> : null}
                  </Button>
                </form>
                <p className="registration-footnote">
                  Organization domain details support manual review and do not
                  automatically verify ownership.
                </p>
              </>
            )}
          </Card>
        )}
      </div>
      <p className="onboarding-copyright">© {new Date().getFullYear()} Infera</p>
    </main>
  )
}
