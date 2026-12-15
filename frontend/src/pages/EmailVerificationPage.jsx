import { Link } from 'react-router-dom'
import { Network } from 'lucide-react'
import EmailVerificationPending from '../auth/EmailVerificationPending'
import { useAuth } from '../auth/AuthContext'

export default function EmailVerificationPage() {
  const { user } = useAuth()
  const invitationToken = window.sessionStorage.getItem('infera.invitation.token')
  const pendingEmail =
    window.sessionStorage.getItem('infera.pendingVerificationEmail') ||
    window.sessionStorage.getItem('infera.pendingInvitationEmail') ||
    ''
  const redirectUrl = new URL(
    invitationToken ? '/accept-invitation' : '/register-organization',
    window.location.origin,
  )
  if (invitationToken) {
    redirectUrl.searchParams.set('token', invitationToken)
  }

  return (
    <main className="registration-screen">
      <header className="onboarding-topbar registration-topbar">
        <Link aria-label="Infera home" className="brand-lockup" to="/">
          <span className="brand-mark">
            <Network aria-hidden="true" size={19} />
          </span>
          <span>infera</span>
        </Link>
      </header>
      <div className="registration-content">
        <EmailVerificationPending
          email={user?.email || pendingEmail}
          emailRedirectTo={redirectUrl.toString()}
        />
      </div>
      <p className="onboarding-copyright">© {new Date().getFullYear()} Infera</p>
    </main>
  )
}
