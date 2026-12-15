import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Clipboard,
  MailPlus,
  RefreshCw,
  UserPlus,
  UsersRound,
} from 'lucide-react'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import {
  Avatar,
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  Input,
  Modal,
  Select,
  Spinner,
  Table,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'

function invitationVariant(status) {
  if (status === 'PENDING') {
    return 'warning'
  }
  if (status === 'ACCEPTED') {
    return 'success'
  }
  if (status === 'EXPIRED' || status === 'REVOKED') {
    return 'neutral'
  }
  return 'neutral'
}

function formatDate(value) {
  return value
    ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(
        new Date(value),
      )
    : '—'
}

export default function TeamPage() {
  const { user } = useAuth()
  const {
    activeOrganization,
    role,
    teamMembers,
    teamLoading,
    teamError,
    refreshMembers,
  } = useWorkspace()
  const notify = useToast()
  const [activeSection, setActiveSection] = useState('members')
  const [inviteOpen, setInviteOpen] = useState(false)
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteRole, setInviteRole] = useState('MEMBER')
  const [inviteError, setInviteError] = useState('')
  const [inviting, setInviting] = useState(false)
  const [invitations, setInvitations] = useState([])
  const [invitationLoading, setInvitationLoading] = useState(false)
  const [invitationError, setInvitationError] = useState(null)
  const [createdInvitation, setCreatedInvitation] = useState(null)
  const [pendingMemberAction, setPendingMemberAction] = useState(null)
  const [pendingInvitationAction, setPendingInvitationAction] = useState(null)
  const [savingAction, setSavingAction] = useState(false)
  const [actionError, setActionError] = useState('')
  const invitationVersion = useRef(0)

  const refreshInvitations = useCallback(async () => {
    if (!activeOrganization?.id || role !== 'ADMIN') {
      return
    }
    const version = ++invitationVersion.current
    setInvitationLoading(true)
    setInvitationError(null)
    try {
      const result = await apiRequest(
        `/organizations/${activeOrganization.id}/invitations`,
      )
      if (version === invitationVersion.current) {
        setInvitations(result)
      }
    } catch (loadError) {
      if (version === invitationVersion.current) {
        setInvitationError(loadError)
      }
    } finally {
      if (version === invitationVersion.current) {
        setInvitationLoading(false)
      }
    }
  }, [activeOrganization, role])

  useEffect(() => {
    let active = true
    Promise.resolve().then(() => {
      if (active && role === 'ADMIN') {
        void refreshInvitations()
      }
    })
    return () => {
      active = false
      invitationVersion.current += 1
    }
  }, [refreshInvitations, role])

  async function createInvitation(event) {
    event.preventDefault()
    setInviteError('')
    setInviting(true)
    try {
      const result = await apiRequest(
        `/organizations/${activeOrganization.id}/invitations`,
        {
          method: 'POST',
          body: JSON.stringify({
            email: inviteEmail.trim(),
            role: inviteRole,
          }),
        },
      )
      setCreatedInvitation(result)
      setInviteOpen(false)
      setInviteEmail('')
      setInviteRole('MEMBER')
      await refreshInvitations()
    } catch (error) {
      setInviteError(error.message)
    } finally {
      setInviting(false)
    }
  }

  function askToUpdateMember(member, change) {
    setActionError('')
    setPendingMemberAction({ member, change })
  }

  async function confirmMemberUpdate() {
    if (!pendingMemberAction) {
      return
    }
    setSavingAction(true)
    setActionError('')
    try {
      await apiRequest(
        `/organizations/${activeOrganization.id}/members/${pendingMemberAction.member.id}`,
        {
          method: 'PATCH',
          body: JSON.stringify(pendingMemberAction.change),
        },
      )
      await refreshMembers()
      const message = pendingMemberAction.change.is_active === false
        ? 'Membership deactivated.'
        : pendingMemberAction.change.is_active === true
          ? 'Membership reactivated.'
          : 'Member role updated.'
      notify(message)
      setPendingMemberAction(null)
    } catch (error) {
      setActionError(error.message)
    } finally {
      setSavingAction(false)
    }
  }

  function askInvitationAction(invitation, action) {
    setActionError('')
    setPendingInvitationAction({ invitation, action })
  }

  async function confirmInvitationAction() {
    if (!pendingInvitationAction) {
      return
    }
    const { invitation, action } = pendingInvitationAction
    setSavingAction(true)
    setActionError('')
    try {
      const result = await apiRequest(
        `/organizations/${activeOrganization.id}/invitations/${invitation.id}/${action}`,
        { method: 'POST' },
      )
      await refreshInvitations()
      if (action === 'replace') {
        setCreatedInvitation(result)
        notify('Replacement invitation created. The previous link is invalid.')
      } else {
        notify('Invitation revoked.')
      }
      setPendingInvitationAction(null)
    } catch (error) {
      setActionError(error.message)
    } finally {
      setSavingAction(false)
    }
  }

  async function copyInvitationLink(link) {
    try {
      await navigator.clipboard.writeText(link)
      notify('Invitation link copied.')
    } catch {
      notify('Could not access the clipboard. Select and copy the link.', 'error')
    }
  }

  if (teamLoading && !teamMembers && role === 'ADMIN') {
    return (
      <div className="page-loading">
        <Spinner label="Loading organization members" />
      </div>
    )
  }

  if (role !== 'ADMIN') {
    return (
      <div className="page-stack">
        <section className="page-heading">
          <div>
            <span className="eyebrow">Organization access</span>
            <h2>Team Members</h2>
            <p>Membership details are available to organization administrators.</p>
          </div>
        </section>
        <EmptyState
          icon={UsersRound}
          title={role === 'MEMBER' ? 'Administrator access required' : 'Team list unavailable'}
          message={
            role === 'MEMBER'
              ? 'You can view your organization-specific role in the top navigation. Ask an administrator to manage team access.'
              : teamError?.message || 'Your organization role could not be verified.'
          }
        />
      </div>
    )
  }

  if (teamError && !teamMembers) {
    return (
      <div className="page-stack">
        <section className="page-heading">
          <div>
            <span className="eyebrow">Organization access</span>
            <h2>Team Members</h2>
            <p>Manage access to {activeOrganization?.name}.</p>
          </div>
        </section>
        <ErrorState
          message={teamError.message}
          onRetry={() => refreshMembers()}
          title="Could not load team members"
        />
      </div>
    )
  }

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Organization access</span>
          <h2>Team Members</h2>
          <p>Manage memberships and invitations for {activeOrganization?.name}.</p>
        </div>
        <Button onClick={() => setInviteOpen(true)}>
          <MailPlus aria-hidden="true" size={17} />
          Invite member
        </Button>
      </section>

      <div aria-label="Team management sections" className="section-tabs" role="tablist">
        <button
          aria-selected={activeSection === 'members'}
          className={activeSection === 'members' ? 'section-tab section-tab-active' : 'section-tab'}
          onClick={() => setActiveSection('members')}
          role="tab"
          type="button"
        >
          Members
          {teamMembers ? <span>{teamMembers.length}</span> : null}
        </button>
        <button
          aria-selected={activeSection === 'invitations'}
          className={activeSection === 'invitations' ? 'section-tab section-tab-active' : 'section-tab'}
          onClick={() => setActiveSection('invitations')}
          role="tab"
          type="button"
        >
          Invitations
          <span>{invitations.length}</span>
        </button>
      </div>

      {activeSection === 'members' ? (
        <Card className="team-card">
          <div className="table-card-heading">
            <div>
              <h3>Organization members</h3>
              <p>
                {teamMembers?.length || 0}{' '}
                {(teamMembers?.length || 0) === 1 ? 'membership' : 'memberships'}
                {' · '}Access is scoped to this organization
              </p>
            </div>
            <Button
              aria-label="Refresh members"
              className="refresh-button"
              onClick={() => refreshMembers()}
              size="small"
              variant="secondary"
            >
              <RefreshCw aria-hidden="true" size={15} />
              Refresh
            </Button>
          </div>

          {teamMembers?.length ? (
            <Table className="team-table">
              <thead>
                <tr>
                  <th scope="col">Member</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                  <th scope="col">Member since</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {teamMembers.map((member) => {
                  const isCurrentUser = member.profile.id === user?.id
                  return (
                    <tr key={member.id}>
                      <td>
                        <div className="team-member-cell">
                          <Avatar name={member.profile.display_name} size="small" />
                          <div>
                            <strong>{member.profile.display_name}</strong>
                            <span>
                              {isCurrentUser ? 'You · ' : ''}
                              {member.profile.id}
                            </span>
                          </div>
                        </div>
                      </td>
                      <td>
                        <Select
                          aria-label={`Role for ${member.profile.display_name}`}
                          className="table-select-field"
                          onChange={(event) => {
                            if (event.target.value !== member.role) {
                              askToUpdateMember(member, { role: event.target.value })
                            }
                          }}
                          value={member.role}
                        >
                          <option value="ADMIN">Admin</option>
                          <option value="MEMBER">Member</option>
                        </Select>
                      </td>
                      <td>
                        <Badge variant={member.is_active ? 'success' : 'neutral'}>
                          <span className="status-dot" />
                          {member.is_active ? 'Active' : 'Inactive'}
                        </Badge>
                      </td>
                      <td>{formatDate(member.created_at)}</td>
                      <td className="table-action-cell">
                        {member.is_active ? (
                          <Button
                            onClick={() => askToUpdateMember(member, { is_active: false })}
                            size="small"
                            variant="ghost-danger"
                          >
                            Deactivate
                          </Button>
                        ) : (
                          <Button
                            onClick={() => askToUpdateMember(member, { is_active: true })}
                            size="small"
                            variant="secondary"
                          >
                            <RefreshCw aria-hidden="true" size={14} />
                            Reactivate
                          </Button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </Table>
          ) : (
            <EmptyState
              icon={UsersRound}
              title="No members found"
              message="Create an invitation and share the link with your teammate."
              action={
                <Button onClick={() => setInviteOpen(true)} size="small">
                  <UserPlus aria-hidden="true" size={16} />
                  Invite member
                </Button>
              }
            />
          )}
        </Card>
      ) : (
        <Card className="team-card">
          <div className="table-card-heading">
            <div>
              <h3>Organization invitations</h3>
              <p>Share each new invitation link manually. Past tokens are not shown.</p>
            </div>
            <Button
              aria-label="Refresh invitations"
              onClick={() => refreshInvitations()}
              size="small"
              variant="secondary"
            >
              <RefreshCw aria-hidden="true" size={15} />
              Refresh
            </Button>
          </div>
          {invitationLoading ? (
            <div className="page-loading">
              <Spinner label="Loading invitation history" />
            </div>
          ) : invitationError ? (
            <ErrorState
              message={invitationError.message}
              onRetry={refreshInvitations}
              title="Could not load invitations"
            />
          ) : invitations.length === 0 ? (
            <EmptyState
              icon={MailPlus}
              title="No invitations yet"
              message="Create an invitation for an employee and share the link with them."
              action={
                <Button onClick={() => setInviteOpen(true)} size="small">
                  <MailPlus aria-hidden="true" size={15} />
                  Create invitation
                </Button>
              }
            />
          ) : (
            <Table className="team-table invitation-table">
              <thead>
                <tr>
                  <th scope="col">Invited email</th>
                  <th scope="col">Role</th>
                  <th scope="col">Status</th>
                  <th scope="col">Created</th>
                  <th scope="col">Expires</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {invitations.map((invitation) => (
                  <tr key={invitation.id}>
                    <td><strong>{invitation.email}</strong></td>
                    <td>{invitation.role === 'ADMIN' ? 'Admin' : 'Member'}</td>
                    <td><Badge variant={invitationVariant(invitation.status)}>{invitation.status}</Badge></td>
                    <td>{formatDate(invitation.created_at)}</td>
                    <td>{formatDate(invitation.expires_at)}</td>
                    <td className="invitation-actions-cell">
                      {invitation.status === 'PENDING' ? (
                        <Button
                          onClick={() => askInvitationAction(invitation, 'revoke')}
                          size="small"
                          variant="ghost-danger"
                        >
                          Revoke
                        </Button>
                      ) : null}
                      {invitation.status !== 'ACCEPTED' ? (
                        <Button
                          onClick={() => askInvitationAction(invitation, 'replace')}
                          size="small"
                          variant="secondary"
                        >
                          Replace
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      <Modal
        description="The invitation is restricted to this organization and its assigned role."
        onClose={() => {
          if (!inviting) {
            setInviteOpen(false)
            setInviteError('')
          }
        }}
        open={inviteOpen}
        title="Invite a team member"
      >
        <form className="modal-form" onSubmit={createInvitation}>
          {inviteError ? (
            <div className="form-alert form-alert-error" role="alert">
              {inviteError}
            </div>
          ) : null}
          <Input
            autoComplete="email"
            label="Employee email"
            onChange={(event) => {
              setInviteEmail(event.target.value)
              setInviteError('')
            }}
            placeholder="teammate@company.com"
            required
            type="email"
            value={inviteEmail}
          />
          <Select
            label="Assigned role"
            onChange={(event) => setInviteRole(event.target.value)}
            value={inviteRole}
          >
            <option value="MEMBER">Member</option>
            <option value="ADMIN">Administrator</option>
          </Select>
          <p className="form-note">
            The generated link is shown once. Share it directly with the
            employee; email delivery is not configured.
          </p>
          <div className="modal-form-actions">
            <Button
              disabled={inviting}
              onClick={() => setInviteOpen(false)}
              variant="secondary"
            >
              Cancel
            </Button>
            <Button loading={inviting} type="submit">
              Create invitation
            </Button>
          </div>
        </form>
      </Modal>

      <Modal
        description="This link contains a one-time invitation token. It will not be available in invitation history."
        onClose={() => setCreatedInvitation(null)}
        open={Boolean(createdInvitation)}
        title="Invitation link ready"
      >
        {createdInvitation ? (
          <div className="created-invitation">
            <div className="form-alert form-alert-success">
              Invitation created for <strong>{createdInvitation.email}</strong> as{' '}
              <strong>{createdInvitation.role}</strong>.
            </div>
            <Input
              label="Invitation link"
              readOnly
              value={createdInvitation.invitation_url}
            />
            <p className="form-note">
              Copy this link now and share it with the invitee manually.
            </p>
            <div className="modal-form-actions">
              <Button
                onClick={() => setCreatedInvitation(null)}
                variant="secondary"
              >
                Close
              </Button>
              <Button
                onClick={() => copyInvitationLink(createdInvitation.invitation_url)}
              >
                <Clipboard aria-hidden="true" size={15} />
                Copy invitation link
              </Button>
            </div>
          </div>
        ) : null}
      </Modal>

      <Modal
        description={
          pendingInvitationAction?.action === 'revoke'
            ? 'The invitation link will no longer be valid.'
            : 'This replaces the previous link and invalidates its token.'
        }
        onClose={() => {
          if (!savingAction) {
            setPendingInvitationAction(null)
            setActionError('')
          }
        }}
        open={Boolean(pendingInvitationAction)}
        title={
          pendingInvitationAction?.action === 'revoke'
            ? 'Revoke invitation?'
            : 'Generate a replacement invitation?'
        }
      >
        {pendingInvitationAction ? (
          <>
            <div className="confirm-member">
              <Avatar email={pendingInvitationAction.invitation.email} size="small" />
              <div>
                <strong>{pendingInvitationAction.invitation.email}</strong>
                <span>
                  {pendingInvitationAction.invitation.role} ·{' '}
                  {pendingInvitationAction.invitation.status}
                </span>
              </div>
            </div>
            {actionError ? (
              <div className="form-alert form-alert-error" role="alert">{actionError}</div>
            ) : null}
            <div className="modal-form-actions">
              <Button
                disabled={savingAction}
                onClick={() => setPendingInvitationAction(null)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                loading={savingAction}
                onClick={confirmInvitationAction}
                variant={pendingInvitationAction.action === 'revoke' ? 'danger' : 'primary'}
              >
                Confirm
              </Button>
            </div>
          </>
        ) : null}
      </Modal>

      <Modal
        description={
          pendingMemberAction?.change.is_active === false
            ? 'This user will lose access to the organization. Their membership can be reactivated later.'
            : pendingMemberAction?.change.is_active === true
              ? 'This user will regain access to the organization.'
              : 'This changes the user’s role in this organization only.'
        }
        onClose={() => {
          if (!savingAction) {
            setPendingMemberAction(null)
            setActionError('')
          }
        }}
        open={Boolean(pendingMemberAction)}
        title={
          pendingMemberAction?.change.is_active === false
            ? 'Deactivate membership?'
            : pendingMemberAction?.change.is_active === true
              ? 'Reactivate membership?'
              : 'Change member role?'
        }
      >
        {actionError ? (
          <div className="form-alert form-alert-error" role="alert">{actionError}</div>
        ) : null}
        {pendingMemberAction?.change.role === 'MEMBER' &&
        pendingMemberAction.member.role === 'ADMIN' ? (
          <div className="form-note form-note-warning">
            The backend prevents demoting the last active administrator.
          </div>
        ) : null}
        {pendingMemberAction ? (
          <div className="confirm-member">
            <Avatar name={pendingMemberAction.member.profile.display_name} size="small" />
            <div>
              <strong>{pendingMemberAction.member.profile.display_name}</strong>
              <span>
                {pendingMemberAction.member.role === 'ADMIN' ? 'Admin' : 'Member'}
                {pendingMemberAction.member.is_active ? ' · Active' : ' · Inactive'}
              </span>
            </div>
          </div>
        ) : null}
        <div className="modal-form-actions">
          <Button
            disabled={savingAction}
            onClick={() => setPendingMemberAction(null)}
            variant="secondary"
          >
            Cancel
          </Button>
          <Button
            loading={savingAction}
            onClick={confirmMemberUpdate}
            variant={pendingMemberAction?.change.is_active === false ? 'danger' : 'primary'}
          >
            Confirm change
          </Button>
        </div>
      </Modal>
    </div>
  )
}
