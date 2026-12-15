import { useState } from 'react'
import {
  ArrowRight,
  Eye,
  EyeOff,
  Network,
  Sparkles,
} from 'lucide-react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { Button, Input } from '../components/ui'
import { useAuth } from './AuthContext'
import EmailVerificationPending from './EmailVerificationPending'

const pendingEmailKey = 'infera.pendingVerificationEmail'

function rememberPendingEmail(email) {
  window.sessionStorage.setItem(pendingEmailKey, email.trim())
}

function authErrorMessage(error) {
  const message = error?.message?.toLowerCase() || ''
  if (message.includes('invalid login credentials')) {
    return 'That email and password combination is not correct.'
  }
  if (message.includes('email not confirmed')) {
    return 'Confirm your email address before signing in.'
  }
  if (message.includes('already registered')) {
    return 'An account already uses this email. Try signing in instead.'
  }
  if (message.includes('password should be')) {
    return 'Choose a stronger password and try again.'
  }
  return error?.message || 'We could not complete that request. Please try again.'
}

function verificationRedirectUrl() {
  const url = new URL('/workspace', window.location.origin)
  const invitationToken = window.sessionStorage.getItem('infera.invitation.token')
  if (invitationToken) {
    url.pathname = '/accept-invitation'
    url.searchParams.set('token', invitationToken)
    return url.toString()
  }
  try {
    const registrationDraft = JSON.parse(
      window.localStorage.getItem('infera.organizationRegistrationDraft') || 'null',
    )
    if (registrationDraft?.submitAfterAuthentication) {
      url.pathname = '/register-organization'
    }
  } catch {
    return url.toString()
  }
  return url.toString()
}

function BrandPanel() {
  return (
    <aside className="auth-brand-panel">
      <Link aria-label="Infera home" className="brand-lockup" to="/login">
        <span className="brand-mark">
          <Network aria-hidden="true" size={20} />
        </span>
        <span>infera</span>
      </Link>
      <div className="brand-copy">
        <span className="eyebrow">
          <Sparkles aria-hidden="true" size={14} />
          Knowledge, connected
        </span>
        <h1>Turning enterprise knowledge into actionable intelligence.</h1>
        <p>
          Bring your organization’s knowledge together and give every team the
          context to move forward.
        </p>
      </div>
      <div aria-hidden="true" className="auth-art">
        <span className="art-orbit orbit-one" />
        <span className="art-orbit orbit-two" />
        <span className="art-core">
          <Network size={34} strokeWidth={1.4} />
        </span>
        <span className="art-node node-one" />
        <span className="art-node node-two" />
        <span className="art-node node-three" />
        <span className="art-node node-four" />
      </div>
      <p className="brand-footnote">Private by design. Built for your teams.</p>
    </aside>
  )
}

export default function AuthPage({ mode, redirectTo }) {
  const isRegister = mode === 'register'
  const isPlatformLogin = mode === 'platform-login'
  const { configured, signIn, signUp, signOut } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [email, setEmail] = useState(
    () => window.sessionStorage.getItem(pendingEmailKey) || '',
  )
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [confirmationPending, setConfirmationPending] = useState(
    () => Boolean(window.sessionStorage.getItem(pendingEmailKey)),
  )

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (isRegister) {
        const redirectUrl = new URL('/verify-email', window.location.origin)
        const result = await signUp(
          email.trim(),
          password,
          displayName.trim(),
          redirectUrl.toString(),
        )
        if (!result.session) {
          rememberPendingEmail(email)
          setConfirmationPending(true)
        } else if ((await apiRequest('/auth/status')).email_verified) {
          window.sessionStorage.removeItem(pendingEmailKey)
          navigate('/overview', { replace: true })
        } else {
          await signOut()
          rememberPendingEmail(email)
          setConfirmationPending(true)
        }
      } else {
        await signIn(email.trim(), password)
        window.sessionStorage.removeItem(pendingEmailKey)
        const invitationPending = window.sessionStorage.getItem(
          'infera.invitation.token',
        )
        const nextDestination = invitationPending
          ? '/accept-invitation'
          : location.state?.from?.pathname || redirectTo || '/workspace'
        navigate(nextDestination, { replace: true })
      }
    } catch (authError) {
      if (authError?.message?.toLowerCase().includes('email not confirmed')) {
        rememberPendingEmail(email)
        setConfirmationPending(true)
        return
      }
      setError(authErrorMessage(authError))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="auth-page">
      <BrandPanel />
      <section className="auth-form-panel">
        <div className="mobile-brand">
          <span className="brand-mark">
            <Network aria-hidden="true" size={19} />
          </span>
          <span>infera</span>
        </div>
        <div className="auth-form-wrap">
          {confirmationPending ? (
            <EmailVerificationPending
              email={email}
              emailRedirectTo={verificationRedirectUrl()}
            />
          ) : (
            <>
              <span className="eyebrow">
                {isRegister
                  ? 'Create your account'
                  : isPlatformLogin
                    ? 'Platform administrator access'
                    : 'Welcome back'}
              </span>
              <h2>
                {isRegister
                  ? 'Get started with Infera'
                  : isPlatformLogin
                    ? 'Platform administrator sign in'
                    : 'Sign in to Infera'}
              </h2>
              <p className="auth-intro">
                {isRegister
                  ? 'Create a secure workspace for your team’s knowledge.'
                  : isPlatformLogin
                    ? 'For platform administrator accounts provisioned by an authorized operator.'
                    : 'Access your organization’s knowledge workspace.'}
              </p>
              {!configured ? (
                <div className="form-alert form-alert-error" role="alert">
                  Authentication is not configured. Add VITE_SUPABASE_URL and
                  VITE_SUPABASE_ANON_KEY to your frontend environment.
                </div>
              ) : null}
              {error ? (
                <div className="form-alert form-alert-error" role="alert">
                  {error}
                </div>
              ) : null}
              <form className="auth-form" onSubmit={handleSubmit}>
                {isRegister ? (
                  <Input
                    autoComplete="name"
                    label="Display name"
                    maxLength={255}
                    onChange={(event) => setDisplayName(event.target.value)}
                    placeholder="How should we address you?"
                    required
                    value={displayName}
                  />
                ) : null}
                <Input
                  autoComplete="email"
                  label="Work email"
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder="you@company.com"
                  required
                  type="email"
                  value={email}
                />
                <div className="password-field">
                  <Input
                    autoComplete={isRegister ? 'new-password' : 'current-password'}
                    label="Password"
                    minLength={isRegister ? 8 : undefined}
                    onChange={(event) => setPassword(event.target.value)}
                    placeholder={isRegister ? 'At least 8 characters' : 'Your password'}
                    required
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                  />
                  <button
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="password-toggle"
                    onClick={() => setShowPassword((visible) => !visible)}
                    type="button"
                  >
                    {showPassword ? (
                      <EyeOff aria-hidden="true" size={17} />
                    ) : (
                      <Eye aria-hidden="true" size={17} />
                    )}
                  </button>
                </div>
                <Button
                  className="auth-submit"
                  disabled={!configured}
                  loading={busy}
                  type="submit"
                >
                  {isRegister ? 'Create account' : 'Sign in'}
                  {!busy ? <ArrowRight aria-hidden="true" size={17} /> : null}
                </Button>
              </form>
              {isPlatformLogin ? (
                <p className="auth-switch">
                  Platform administrator access is granted separately; this
                  sign-in page does not create administrator privileges.
                </p>
              ) : (
                <p className="auth-switch">
                  {isRegister ? 'Already have an account?' : 'New to Infera?'}{' '}
                  <Link
                    className="auth-text-link"
                    to={isRegister ? '/login' : '/register-organization'}
                  >
                    {isRegister ? 'Sign in' : 'Register an organization'}
                  </Link>
                </p>
              )}
              <p className="auth-security-note">
                Your credentials are managed securely by Supabase Auth.
              </p>
            </>
          )}
        </div>
        <p className="auth-copyright">© {new Date().getFullYear()} Infera</p>
      </section>
    </main>
  )
}
