import { useEffect, useState } from 'react'
import { Clock3, LockKeyhole } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui'
import { useAuth } from './AuthContext'

const cooldownKey = 'infera.emailVerificationResendAt'
const cooldownDurationSeconds = 60

function getRemainingSeconds() {
  const deadline = Number(window.sessionStorage.getItem(cooldownKey) || 0)
  return Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
}

export default function EmailVerificationPending({
  email,
  emailRedirectTo,
  onVerifiedEmail,
}) {
  const { resendSignupConfirmation } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [remainingSeconds, setRemainingSeconds] = useState(getRemainingSeconds)

  useEffect(() => {
    const timer = window.setInterval(() => {
      setRemainingSeconds(getRemainingSeconds())
    }, 1000)
    return () => window.clearInterval(timer)
  }, [])

  async function resend() {
    if (!email || remainingSeconds > 0 || busy) {
      return
    }
    setBusy(true)
    setError('')
    setMessage('')
    const deadline = Date.now() + cooldownDurationSeconds * 1000
    window.sessionStorage.setItem(cooldownKey, String(deadline))
    setRemainingSeconds(cooldownDurationSeconds)
    try {
      await resendSignupConfirmation(email, emailRedirectTo)
      setMessage(
        'Supabase accepted the confirmation request. This does not confirm delivery; check your inbox and spam folder.',
      )
    } catch (resendError) {
      setError(resendError.message || 'Could not request a confirmation email.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="confirmation-card" aria-live="polite">
      <span className="confirmation-icon">
        <LockKeyhole aria-hidden="true" size={22} />
      </span>
      <span className="eyebrow">Email verification required</span>
      <h2>Verify your email to continue</h2>
      <p>
        {email
          ? <>A confirmation message may be sent to <strong>{email}</strong>. Follow its link to continue.</>
          : 'A confirmation message may be sent to your registered email address. Follow its link to continue.'}
        {' '}You will return to your original onboarding flow after verification.
      </p>
      {error ? (
        <div className="form-alert form-alert-error" role="alert">{error}</div>
      ) : null}
      {message ? (
        <div className="form-alert form-alert-success" role="status">{message}</div>
      ) : null}
      <Button
        className="auth-submit"
        disabled={!email || remainingSeconds > 0}
        loading={busy}
        onClick={resend}
        variant="secondary"
      >
        {remainingSeconds > 0 ? (
          <>
            <Clock3 aria-hidden="true" size={15} />
            Resend available in {remainingSeconds}s
          </>
        ) : (
          'Resend confirmation email'
        )}
      </Button>
      {onVerifiedEmail ? (
        <Button onClick={onVerifiedEmail} variant="ghost">
          I have verified my email
        </Button>
      ) : null}
      <Link className="auth-text-link confirmation-back" to="/login">
        Return to sign in
      </Link>
    </div>
  )
}
