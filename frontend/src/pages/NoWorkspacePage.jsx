import { Building2, Link2, LogOut, Network, ShieldCheck } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { Button, Card } from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'

export default function NoWorkspacePage() {
  const { user, signOut } = useAuth()
  const { capabilities, registrationRequests } = useWorkspace()
  const navigate = useNavigate()
  const notify = useToast()

  async function handleSignOut() {
    try {
      await signOut()
      navigate('/', { replace: true })
    } catch (error) {
      notify(error.message, 'error')
    }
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
        <Button onClick={handleSignOut} size="small" variant="ghost">
          <LogOut aria-hidden="true" size={15} />
          Sign out
        </Button>
      </header>
      <div className="registration-content">
        <span className="registration-icon">
          <Network aria-hidden="true" size={22} />
        </span>
        <span className="eyebrow">Workspace access</span>
        <h1>No workspace is available yet</h1>
        <p className="registration-lead">
          {user?.email
            ? `Signed in as ${user.email}. Continue through an approved organization request or a valid invitation.`
            : 'Continue through an approved organization request or a valid invitation.'}
        </p>
        <Card className="registration-card no-workspace-card">
          {registrationRequests.length > 0 ? (
            <Link className="no-workspace-option" to="/registration-status">
              <span className="entry-option-icon">
                <Building2 aria-hidden="true" size={18} />
              </span>
              <span>
                <strong>View organization registration</strong>
                <small>
                  Latest status: {registrationRequests[0].status.toLowerCase()}
                </small>
              </span>
            </Link>
          ) : (
            <Link className="no-workspace-option" to="/register-organization">
              <span className="entry-option-icon">
                <Building2 aria-hidden="true" size={18} />
              </span>
              <span>
                <strong>Register an organization</strong>
                <small>Submit a request for platform administrator review.</small>
              </span>
            </Link>
          )}
          <Link className="no-workspace-option" to="/join">
            <span className="entry-option-icon">
              <Link2 aria-hidden="true" size={18} />
            </span>
            <span>
              <strong>Join your organization</strong>
              <small>Continue with an invitation link from an admin.</small>
            </span>
          </Link>
          {capabilities.is_platform_admin ? (
            <Link className="no-workspace-option" to="/platform">
              <span className="entry-option-icon">
                <ShieldCheck aria-hidden="true" size={18} />
              </span>
              <span>
                <strong>Platform administration</strong>
                <small>Review organization registration requests.</small>
              </span>
            </Link>
          ) : null}
        </Card>
      </div>
      <p className="onboarding-copyright">© {new Date().getFullYear()} Infera</p>
    </main>
  )
}
