import { ArrowRight, Building2, LogIn, Network, UserRoundPlus } from 'lucide-react'
import { Link } from 'react-router-dom'

const entryOptions = [
  {
    icon: LogIn,
    title: 'Sign in',
    description: 'Continue to your organization or platform workspace.',
    to: '/login',
    action: 'Sign in to Infera',
  },
  {
    icon: Building2,
    title: 'Register an organization',
    description: 'Submit your organization for review and approval.',
    to: '/register-organization',
    action: 'Start organization registration',
  },
  {
    icon: UserRoundPlus,
    title: 'Join your organization',
    description: 'Accept an invitation shared by your organization admin.',
    to: '/join',
    action: 'Use an invitation',
  },
]

export default function AuthLandingPage() {
  return (
    <main className="auth-page entry-page">
      <aside className="auth-brand-panel">
        <Link aria-label="Infera home" className="brand-lockup" to="/">
          <span className="brand-mark">
            <Network aria-hidden="true" size={20} />
          </span>
          <span>infera</span>
        </Link>
        <div className="brand-copy">
          <span className="eyebrow">Knowledge, connected</span>
          <h1>Turning enterprise knowledge into actionable intelligence.</h1>
          <p>
            A secure home for your organization’s knowledge, people and
            AI-assisted work.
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
      <section className="auth-form-panel entry-options-panel">
        <div className="mobile-brand">
          <span className="brand-mark">
            <Network aria-hidden="true" size={19} />
          </span>
          <span>infera</span>
        </div>
        <div className="entry-options-wrap">
          <span className="eyebrow">Welcome to Infera</span>
          <h2>How would you like to continue?</h2>
          <p className="auth-intro">
            Choose the path that matches your organization access.
          </p>
          <div className="entry-options">
            {entryOptions.map(({ icon: Icon, ...option }) => (
              <Link
                className="entry-option-card"
                key={option.to}
                to={option.to}
              >
                <span className="entry-option-icon">
                  <Icon aria-hidden="true" size={19} />
                </span>
                <span className="entry-option-copy">
                  <strong>{option.title}</strong>
                  <small>{option.description}</small>
                  <span className="entry-option-action">
                    {option.action}
                    <ArrowRight aria-hidden="true" size={15} />
                  </span>
                </span>
              </Link>
            ))}
          </div>
          <p className="auth-security-note">
            Your credentials are managed securely by Supabase Auth.
          </p>
          <p className="auth-switch">
            Platform administrator?{' '}
            <Link className="auth-text-link" to="/platform/login">
              Sign in to platform administration
            </Link>
          </p>
        </div>
        <p className="auth-copyright">© {new Date().getFullYear()} Infera</p>
      </section>
    </main>
  )
}
