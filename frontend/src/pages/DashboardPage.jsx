import {
  ArrowUpRight,
  Building2,
  CircleCheck,
  Copy,
  ShieldCheck,
  UsersRound,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  Avatar,
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Skeleton,
  Table,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useAuth } from '../auth/AuthContext'
import { useWorkspace } from '../workspace/useWorkspace'

function StatCard({ icon: Icon, label, value, note, variant = 'default' }) {
  return (
    <Card className={`overview-stat overview-stat-${variant}`}>
      <div className="overview-stat-heading">
        <span className="overview-stat-icon">
          <Icon aria-hidden="true" size={18} />
        </span>
        <span>{label}</span>
      </div>
      <strong className="overview-stat-value">{value}</strong>
      <span className="overview-stat-note">{note}</span>
    </Card>
  )
}

export default function DashboardPage() {
  const { session, user } = useAuth()
  const {
    activeOrganization,
    profile,
    role,
    teamMembers,
    teamLoading,
    teamError,
    refreshMembers,
  } = useWorkspace()
  const notify = useToast()
  const displayName = profile?.display_name || user?.email?.split('@')[0] || 'there'
  const email = session?.user?.email || user?.email || '—'
  async function copyOrganizationId() {
    try {
      await navigator.clipboard.writeText(activeOrganization.id)
      notify('Organization ID copied.')
    } catch {
      notify('Could not access the clipboard. Select the ID to copy it.', 'error')
    }
  }

  return (
    <div className="page-stack">
      <section className="page-heading overview-heading">
        <div>
          <span className="eyebrow">Your workspace</span>
          <h2>Good to see you, {displayName}</h2>
          <p>Here’s the current setup for your organization.</p>
        </div>
        <Badge variant="success">
          <CircleCheck aria-hidden="true" size={14} />
          Workspace active
        </Badge>
      </section>

      <div className="overview-grid">
        <StatCard
          icon={Building2}
          label="Organization"
          note={activeOrganization?.slug || 'Workspace slug'}
          value={activeOrganization?.name || '—'}
        />
        <StatCard
          icon={ShieldCheck}
          label="Your access"
          note="Organization-specific role"
          value={
            role ? (
              <span className="stat-role-value">
                {role === 'ADMIN' ? 'Administrator' : 'Member'}
              </span>
            ) : (
              <Skeleton height="26px" width="130px" />
            )
          }
          variant="purple"
        />
        <StatCard
          icon={UsersRound}
          label="Team members"
          note={
            role === 'ADMIN'
              ? 'Including inactive memberships'
              : 'Visible to organization administrators'
          }
          value={
            teamLoading && !teamMembers ? (
              <Skeleton height="26px" width="48px" />
            ) : teamMembers ? (
              teamMembers.length
            ) : (
              '—'
            )
          }
        />
      </div>

      <div className="overview-lower-grid">
        <Card className="overview-card">
          <div className="card-heading">
            <div>
              <h3>Organization details</h3>
              <p>Identity and access for your current workspace.</p>
            </div>
            <Building2 aria-hidden="true" className="subtle-heading-icon" size={19} />
          </div>
          <dl className="detail-list">
            <div>
              <dt>Name</dt>
              <dd>{activeOrganization?.name || '—'}</dd>
            </div>
            <div>
              <dt>URL slug</dt>
              <dd>
                <code className="inline-code">{activeOrganization?.slug || '—'}</code>
              </dd>
            </div>
            <div>
              <dt>Organization ID</dt>
              <dd className="copyable-value">
                <code className="inline-code">{activeOrganization?.id || '—'}</code>
                <button
                  aria-label="Copy organization ID"
                  className="inline-icon-button"
                  onClick={copyOrganizationId}
                  type="button"
                >
                  <Copy aria-hidden="true" size={14} />
                </button>
              </dd>
            </div>
            <div>
              <dt>Signed in as</dt>
              <dd>{email}</dd>
            </div>
          </dl>
          <Link className="text-link inline-link" to="/organization">
            Organization settings <ArrowUpRight aria-hidden="true" size={15} />
          </Link>
        </Card>

        <Card className="overview-card team-overview-card">
          <div className="card-heading">
            <div>
              <h3>Team</h3>
              <p>People with access to this organization.</p>
            </div>
            <Link aria-label="View team members" className="icon-button" to="/team">
              <ArrowUpRight aria-hidden="true" size={17} />
            </Link>
          </div>
          {teamLoading && !teamMembers ? (
            <div className="team-preview-skeleton">
              <Skeleton height="42px" />
              <Skeleton height="42px" />
              <Skeleton height="42px" />
            </div>
          ) : teamMembers ? (
            <Table className="team-preview-table">
              <thead>
                <tr>
                  <th scope="col">Member</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {teamMembers.slice(0, 4).map((member) => (
                  <tr key={member.id}>
                    <td>
                      <span className="table-person">
                        <Avatar
                          name={member.profile.display_name}
                          size="small"
                        />
                        <span>{member.profile.display_name}</span>
                      </span>
                    </td>
                    <td>
                      <Badge variant={member.role === 'ADMIN' ? 'purple' : 'neutral'}>
                        {member.role === 'ADMIN' ? 'Admin' : 'Member'}
                      </Badge>
                    </td>
                    <td>
                      <Badge variant={member.is_active ? 'success' : 'neutral'}>
                        {member.is_active ? 'Active' : 'Inactive'}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : role === 'MEMBER' && teamError?.status === 403 ? (
            <EmptyState
              icon={UsersRound}
              title="Team overview is private"
              message="Only organization administrators can view the member directory."
            />
          ) : teamError ? (
            <ErrorState
              message={teamError.message}
              onRetry={() => refreshMembers()}
              title="Team information unavailable"
            />
          ) : (
            <EmptyState
              icon={UsersRound}
              title="No team information"
              message="Membership data is not available for this workspace."
            />
          )}
          {role === 'ADMIN' ? (
            <Link className="text-link inline-link" to="/team">
              Manage team <ArrowUpRight aria-hidden="true" size={15} />
            </Link>
          ) : null}
        </Card>
      </div>

      <Card className="account-strip">
        <div className="account-strip-main">
          <Avatar email={email} name={profile?.display_name} />
          <div>
            <strong>{profile?.display_name || email}</strong>
            <span>{email}</span>
          </div>
        </div>
        <div className="account-strip-right">
          <Badge variant={role === 'ADMIN' ? 'purple' : 'neutral'}>
            {role === 'ADMIN' ? 'Administrator' : role === 'MEMBER' ? 'Member' : 'Role loading'}
          </Badge>
          <Link className="button button-secondary button-small" to="/profile">
            View profile
          </Link>
        </div>
      </Card>
    </div>
  )
}
