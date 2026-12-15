import { useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Building2,
  Clock3,
  Eye,
  EyeOff,
  Link2,
  Network,
} from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { apiRequest, publicApiRequest } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { Button, Card, Input, Spinner } from '../components/ui'
import { useToast } from '../components/useToast'
import EmailVerificationPending from '../auth/EmailVerificationPending'
import { useWorkspace } from '../workspace/useWorkspace'

const invitationStorageKey = 'infera.invitation.token'
const pendingInvitationEmailKey = 'infera.pendingInvitationEmail'

function extractToken(value) {
  const input = value.trim()
  if (!input) {
    return ''
  }
  try {
    return new URL(input).searchParams.get('token') || input
  } catch {
    return input
  }
}

function formatExpiry(value) {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

export default function InvitationPage() {
  const location = useLocation()
  const navigate = useNavigate()
  const { session, signIn, signUp, signOut } = useAuth()
  const { refreshWorkspace, verificationRequired } = useWorkspace()
  const notify = useToast()
  const queryToken = new URLSearchParams(location.search).get('token') || ''
  const [token, setToken] = useState(
    () => queryToken || window.sessionStorage.getItem(invitationStorageKey) || '',
  )
  const verificationRedirectUrl = new URL(
    '/accept-invitation',
    window.location.origin,
  )
  if (token) {
    verificationRedirectUrl.searchParams.set('token', token)
  }
  const [linkInput, setLinkInput] = useState('')
  const [invite, setInvite] = useState(null)
  const [validating, setValidating] = useState(Boolean(token))
  const [validationError, setValidationError] = useState('')
  const [mode, setMode] = useState('signin')
  const [email, setEmail] = useState(
    () => window.sessionStorage.getItem(pendingInvitationEmailKey) || '',
  )
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirmationPending, setConfirmationPending] = useState(
    () => Boolean(window.sessionStorage.getItem(pendingInvitationEmailKey)),
  )
  const validationVersion = useRef(0)

  useEffect(() => {
    if (!queryToken) {
      return
    }
    window.sessionStorage.setItem(invitationStorageKey, queryToken)
    navigate('/accept-invitation', { replace: true })
  }, [navigate, queryToken])

  useEffect(() => {
    const version = ++validationVersion.current
    if (!token) {
      return undefined
    }
    let active = true
    publicApiRequest('/invitations/validate', {
      method: 'POST',
      body: JSON.stringify({ token }),
    })
      .then((result) => {
        if (active && version === validationVersion.current) {
          setInvite(result)
        }
      })
      .catch((requestError) => {
        if (active && version === validationVersion.current) {
          setValidationError(requestError.message)
          if (requestError.status === 410 || requestError.status === 404) {
            window.sessionStorage.removeItem(invitationStorageKey)
            window.sessionStorage.removeItem(pendingInvitationEmailKey)
          }
        }
      })
      .finally(() => {
        if (active && version === validationVersion.current) {
          setValidating(false)
        }
      })
    return () => {
      active = false
    }
  }, [token])

  async function acceptInvitation() {
    setBusy(true)
    setError('')
    try {
      const result = await apiRequest('/invitations/accept', {
        method: 'POST',
        body: JSON.stringify({ token }),
      })
      window.sessionStorage.removeItem(invitationStorageKey)
      window.sessionStorage.removeItem(pendingInvitationEmailKey)
      await refreshWorkspace()
      notify(
        `You joined ${result.organization_name} as ${result.membership.role === 'ADMIN' ? 'an administrator' : 'a member'}.`,
      )
      navigate('/workspace', { replace: true })
    } catch (acceptError) {
      setError(acceptError.message)
    } finally {
      setBusy(false)
    }
  }

  async function handleSignIn(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await signIn(email.trim(), password)
      await acceptInvitation()
    } catch (signInError) {
      if (signInError?.message?.toLowerCase().includes('email not confirmed')) {
        window.sessionStorage.setItem(
          pendingInvitationEmailKey,
          email.trim(),
        )
        setConfirmationPending(true)
        setBusy(false)
        return
      }
      setError(signInError.message)
      setBusy(false)
    }
  }

  async function handleSignUp(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      setBusy(false)
      return
    }
    try {
      const result = await signUp(
        email.trim(),
        password,
        displayName.trim(),
        verificationRedirectUrl.toString(),
      )
      if (result.session) {
        const status = await apiRequest('/auth/status')
        if (!status.email_verified) {
          await signOut()
          window.sessionStorage.setItem(
            pendingInvitationEmailKey,
            email.trim(),
          )
          setConfirmationPending(true)
        } else {
          await acceptInvitation()
        }
      } else {
        window.sessionStorage.setItem(
          pendingInvitationEmailKey,
          email.trim(),
        )
        setConfirmationPending(true)
      }
    } catch (signupError) {
      setError(signupError.message)
      setBusy(false)
    }
  }

  async function handleSignOut() {
    setBusy(true)
    try {
      await signOut()
      setError('')
    } catch (signoutError) {
      setError(signoutError.message)
    } finally {
      setBusy(false)
    }
  }

  function submitLink(event) {
    event.preventDefault()
    const nextToken = extractToken(linkInput)
    if (!nextToken) {
      setValidationError('Paste the invitation link or token to continue.')
      return
    }
    window.sessionStorage.setItem(invitationStorageKey, nextToken)
    setValidating(true)
    setInvite(null)
    setValidationError('')
    setToken(nextToken)
    setLinkInput('')
  }

  return (
    <main className="registration-screen invitation-screen">
      <header className="onboarding-topbar registration-topbar">
        <Link aria-label="Infera home" className="brand-lockup" to="/">
          <span className="brand-mark">
            <Network aria-hidden="true" size={19} />
          </span>
          <span>infera</span>
        </Link>
        {session ? (
          <Button onClick={handleSignOut} size="small" variant="ghost">
            Sign out
          </Button>
        ) : (
          <Link className="text-button" to="/login">
            Sign in
          </Link>
        )}
      </header>
      <div className="registration-content invitation-content">
        <span className="registration-icon">
          <Link2 aria-hidden="true" size={22} />
        </span>
        <span className="eyebrow">Organization invitation</span>
        <h1>Join your organization</h1>
        <p className="registration-lead">
          Use the invitation link shared by your organization administrator.
        </p>

        {!token ? (
          <Card className="registration-card">
            <form className="registration-form" onSubmit={submitLink}>
              {validationError ? (
                <div className="form-alert form-alert-error" role="alert">
                  {validationError}
                </div>
              ) : null}
              <Input
                autoComplete="off"
                label="Invitation link or token"
                onChange={(event) => {
                  setLinkInput(event.target.value)
                  setValidationError('')
                }}
                placeholder="Paste the link from your administrator"
                required
                value={linkInput}
              />
              <Button className="registration-submit" type="submit">
                Validate invitation <ArrowRight aria-hidden="true" size={16} />
              </Button>
            </form>
          </Card>
        ) : validating ? (
          <Card className="registration-card invitation-loading">
            <Spinner label="Validating invitation" />
          </Card>
        ) : validationError ? (
          <Card className="registration-card">
            <div className="form-alert form-alert-error" role="alert">
              <strong>Invitation is unavailable.</strong> {validationError}
            </div>
            <p className="invitation-contract-note">
              The backend reports invalid, expired, revoked or already accepted
              invitations with the same response. Ask your organization
              administrator for a new link.
            </p>
            <Button
              onClick={() => {
                window.sessionStorage.removeItem(invitationStorageKey)
                setToken('')
                setInvite(null)
                setValidating(false)
                setValidationError('')
              }}
              variant="secondary"
            >
              Enter another invitation
            </Button>
          </Card>
        ) : invite ? (
          <Card className="registration-card invitation-card">
            <div className="invitation-organization">
              <span className="settings-icon">
                <Building2 aria-hidden="true" size={19} />
              </span>
              <div>
                <span>Organization</span>
                <strong>{invite.organization_name}</strong>
              </div>
            </div>
            <div className="invitation-expiry">
              <Clock3 aria-hidden="true" size={16} />
              <span>Valid until {formatExpiry(invite.expires_at)}</span>
            </div>
            <div className="form-alert form-alert-warning invitation-contract-note">
              The backend does not return the invited email or assigned role
              during validation. Use the email address your administrator
              invited; the backend checks it and assigns the saved role when you
              accept.
            </div>
            {error ? (
              <div className="form-alert form-alert-error" role="alert">
                {error}
              </div>
            ) : null}
            {(confirmationPending && !session) || verificationRequired ? (
              <EmailVerificationPending
                email={session?.user?.email || email}
                emailRedirectTo={verificationRedirectUrl.toString()}
                onVerifiedEmail={session ? refreshWorkspace : undefined}
              />
            ) : session ? (
              <div className="invitation-accept-action">
                <p>
                  Signed in as <strong>{session.user.email}</strong>. The
                  backend will verify this email matches the invitation.
                </p>
                <Button loading={busy} onClick={acceptInvitation}>
                  Accept invitation <ArrowRight aria-hidden="true" size={16} />
                </Button>
              </div>
            ) : (
              <>
                <div aria-label="Invitation account options" className="auth-mode-tabs" role="tablist">
                  <button
                    aria-selected={mode === 'signin'}
                    className={mode === 'signin' ? 'auth-mode-tab auth-mode-tab-active' : 'auth-mode-tab'}
                    onClick={() => {
                      setMode('signin')
                      setError('')
                    }}
                    role="tab"
                    type="button"
                  >
                    Sign in
                  </button>
                  <button
                    aria-selected={mode === 'signup'}
                    className={mode === 'signup' ? 'auth-mode-tab auth-mode-tab-active' : 'auth-mode-tab'}
                    onClick={() => {
                      setMode('signup')
                      setError('')
                    }}
                    role="tab"
                    type="button"
                  >
                    Create account
                  </button>
                </div>
                {mode === 'signin' ? (
                  <form className="registration-form" onSubmit={handleSignIn}>
                    <Input
                      autoComplete="email"
                      label="Invited work email"
                      onChange={(event) => setEmail(event.target.value)}
                      required
                      type="email"
                      value={email}
                    />
                    <div className="password-field">
                      <Input
                        autoComplete="current-password"
                        label="Password"
                        onChange={(event) => setPassword(event.target.value)}
                        required
                        type={showPassword ? 'text' : 'password'}
                        value={password}
                      />
                      <button
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        className="password-toggle"
                        onClick={() => setShowPassword((value) => !value)}
                        type="button"
                      >
                        {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                      </button>
                    </div>
                    <Button className="registration-submit" loading={busy} type="submit">
                      Sign in and accept <ArrowRight aria-hidden="true" size={16} />
                    </Button>
                  </form>
                ) : (
                  <form className="registration-form" onSubmit={handleSignUp}>
                    <Input
                      autoComplete="name"
                      label="Full name"
                      maxLength={255}
                      onChange={(event) => setDisplayName(event.target.value)}
                      required
                      value={displayName}
                    />
                    <Input
                      autoComplete="email"
                      hint="Use the address the organization administrator invited."
                      label="Invited work email"
                      onChange={(event) => setEmail(event.target.value)}
                      required
                      type="email"
                      value={email}
                    />
                    <div className="password-field">
                      <Input
                        autoComplete="new-password"
                        label="Password"
                        minLength={8}
                        onChange={(event) => setPassword(event.target.value)}
                        required
                        type={showPassword ? 'text' : 'password'}
                        value={password}
                      />
                      <button
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        className="password-toggle"
                        onClick={() => setShowPassword((value) => !value)}
                        type="button"
                      >
                        {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                      </button>
                    </div>
                    <Input
                      autoComplete="new-password"
                      error={
                        confirmPassword && password !== confirmPassword
                          ? 'Passwords do not match.'
                          : ''
                      }
                      label="Confirm password"
                      minLength={8}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      required
                      type="password"
                      value={confirmPassword}
                    />
                    <Button
                      className="registration-submit"
                      disabled={
                        confirmPassword.length > 0 && password !== confirmPassword
                      }
                      loading={busy}
                      type="submit"
                    >
                      Create account and continue
                      {!busy ? <ArrowRight aria-hidden="true" size={16} /> : null}
                    </Button>
                  </form>
                )}
              </>
            )}
          </Card>
        ) : null}
      </div>
      <p className="onboarding-copyright">© {new Date().getFullYear()} Infera</p>
    </main>
  )
}
