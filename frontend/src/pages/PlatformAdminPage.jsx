import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Building2,
  CheckCircle2,
  Clock3,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react'
import { apiRequest } from '../api/client'
import {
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

const requestStatuses = ['PENDING', 'APPROVED', 'REJECTED']

async function fetchAllRequests(status) {
  const allRequests = []
  let offset = 0
  while (true) {
    const page = await apiRequest(
      `/platform/organization-registrations?status=${status}&offset=${offset}&limit=100`,
    )
    allRequests.push(...page)
    if (page.length < 100) {
      return allRequests
    }
    offset += page.length
  }
}

function formatDate(value, options = { dateStyle: 'medium' }) {
  return value
    ? new Intl.DateTimeFormat(undefined, options).format(new Date(value))
    : '—'
}

function StatusBadge({ status }) {
  const variants = {
    PENDING: 'warning',
    APPROVED: 'success',
    REJECTED: 'danger',
  }
  return <Badge variant={variants[status] || 'neutral'}>{status}</Badge>
}

export default function PlatformAdminPage() {
  const { capabilities, organizations } = useWorkspace()
  const notify = useToast()
  const [requestsByStatus, setRequestsByStatus] = useState({
    PENDING: [],
    APPROVED: [],
    REJECTED: [],
  })
  const [filter, setFilter] = useState('PENDING')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)
  const [selectedRequest, setSelectedRequest] = useState(null)
  const [reviewAction, setReviewAction] = useState('')
  const [organizationSlug, setOrganizationSlug] = useState('')
  const [rejectionReason, setRejectionReason] = useState('')
  const [reviewError, setReviewError] = useState('')
  const [saving, setSaving] = useState(false)
  const [refreshVersion, setRefreshVersion] = useState(0)
  const requestVersion = useRef(0)

  const refreshRequests = useCallback(async () => {
    const version = ++requestVersion.current
    setLoading(true)
    setError(null)
    try {
      const results = await Promise.all(
        requestStatuses.map((status) => fetchAllRequests(status)),
      )
      if (version === requestVersion.current) {
        setRequestsByStatus(
          Object.fromEntries(
            requestStatuses.map((status, index) => [status, results[index]]),
          ),
        )
      }
    } catch (loadError) {
      if (version === requestVersion.current) {
        setError(loadError)
      }
    } finally {
      if (version === requestVersion.current) {
        setLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    Promise.resolve().then(() => refreshRequests())
    return () => {
      requestVersion.current += 1
    }
  }, [refreshRequests, refreshVersion])

  const filteredRequests = useMemo(
    () => requestsByStatus[filter] || [],
    [filter, requestsByStatus],
  )

  function openRequest(request) {
    setSelectedRequest(request)
    setReviewAction('')
    setReviewError('')
    setOrganizationSlug('')
    setRejectionReason('')
  }

  function closeRequest() {
    if (!saving) {
      setSelectedRequest(null)
      setReviewAction('')
      setReviewError('')
    }
  }

  async function submitReview(event) {
    event.preventDefault()
    if (!selectedRequest || !reviewAction) {
      return
    }
    setSaving(true)
    setReviewError('')
    const path = `/platform/organization-registrations/${selectedRequest.id}/${reviewAction}`
    const body =
      reviewAction === 'approve'
        ? organizationSlug.trim()
          ? { organization_slug: organizationSlug.trim() }
          : {}
        : { rejection_reason: rejectionReason.trim() || null }
    try {
      await apiRequest(path, {
        method: 'POST',
        body: JSON.stringify(body),
      })
      notify(
        reviewAction === 'approve'
          ? 'Organization registration approved.'
          : 'Organization registration rejected.',
      )
      setSelectedRequest(null)
      setReviewAction('')
      setRefreshVersion((value) => value + 1)
    } catch (reviewFailure) {
      setReviewError(reviewFailure.message)
    } finally {
      setSaving(false)
    }
  }

  if (!capabilities.is_platform_admin) {
    return (
      <div className="page-stack">
        <ErrorState
          title="Platform administrator access required"
          message="Your account does not have platform administrator capability."
        />
      </div>
    )
  }

  const allOrganizations = organizations.length > 0

  return (
    <div className="page-stack">
      <section className="page-heading">
        <div>
          <span className="eyebrow">Platform administration</span>
          <h2>Organization registrations</h2>
          <p>Review and decide organization access requests.</p>
        </div>
        <Button
          onClick={() => setRefreshVersion((value) => value + 1)}
          size="small"
          variant="secondary"
        >
          <RefreshCw aria-hidden="true" size={15} />
          Refresh
        </Button>
      </section>

      <div className="platform-stat-grid">
        {[
          { key: 'PENDING', icon: Clock3, label: 'Pending review' },
          { key: 'APPROVED', icon: CheckCircle2, label: 'Approved' },
          { key: 'REJECTED', icon: XCircle, label: 'Rejected' },
        ].map(({ key, icon: Icon, label }) => (
          <Card className="platform-stat-card" key={key}>
            <span className="platform-stat-icon">
              <Icon aria-hidden="true" size={18} />
            </span>
            <span>{label}</span>
            <strong>{loading ? '—' : requestsByStatus[key].length}</strong>
          </Card>
        ))}
      </div>

      {allOrganizations ? (
        <Card className="platform-context-card">
          <ShieldCheck aria-hidden="true" size={17} />
          <span>
            Platform administration is separate from your organization
            memberships. Your account has access to {organizations.length}{' '}
            organization workspace{organizations.length === 1 ? '' : 's'}.
          </span>
        </Card>
      ) : null}

      <Card className="platform-requests-card">
        <div className="table-card-heading">
          <div>
            <h3>Registration requests</h3>
            <p>Applicant and organization details returned by the backend.</p>
          </div>
          <Select
            aria-label="Filter organization registrations by status"
            className="platform-filter"
            onChange={(event) => setFilter(event.target.value)}
            value={filter}
          >
            {requestStatuses.map((status) => (
              <option key={status} value={status}>
                {status.charAt(0) + status.slice(1).toLowerCase()}
              </option>
            ))}
          </Select>
        </div>

        {loading ? (
          <div className="page-loading">
            <Spinner label="Loading organization registration requests" />
          </div>
        ) : error ? (
          <ErrorState
            message={error.message}
            onRetry={() => setRefreshVersion((value) => value + 1)}
            title="Could not load registration requests"
          />
        ) : filteredRequests.length === 0 ? (
          <EmptyState
            icon={Building2}
            title={`No ${filter.toLowerCase()} requests`}
            message="Requests matching this status will appear here."
          />
        ) : (
          <Table className="platform-request-table">
            <thead>
              <tr>
                <th scope="col">Organization</th>
                <th scope="col">Domain</th>
                <th scope="col">Applicant ID</th>
                <th scope="col">Submitted</th>
                <th scope="col">Status</th>
                <th scope="col">
                  <span className="sr-only">Details</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {filteredRequests.map((request) => (
                <tr key={request.id}>
                  <td>
                    <strong>{request.organization_name}</strong>
                  </td>
                  <td>{request.organization_domain}</td>
                  <td>
                    <code className="inline-code">{request.requested_by}</code>
                  </td>
                  <td>{formatDate(request.created_at)}</td>
                  <td>
                    <StatusBadge status={request.status} />
                  </td>
                  <td className="table-action-cell">
                    <Button
                      onClick={() => openRequest(request)}
                      size="small"
                      variant="secondary"
                    >
                      View
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      <Modal
        className="platform-request-modal"
        description="Review the submitted organization information and current decision."
        onClose={closeRequest}
        open={Boolean(selectedRequest)}
        title={
          reviewAction === 'approve'
            ? 'Approve registration?'
            : reviewAction === 'reject'
              ? 'Reject registration?'
              : 'Registration request'
        }
      >
        {selectedRequest ? (
          reviewAction ? (
            <form className="modal-form" onSubmit={submitReview}>
              <p className="registration-lead">
                {reviewAction === 'approve'
                  ? `Approving ${selectedRequest.organization_name} creates its workspace and assigns the applicant an ADMIN membership.`
                  : `Rejecting ${selectedRequest.organization_name} will record this decision for the applicant.`}
              </p>
              {reviewAction === 'approve' ? (
                <Input
                  autoComplete="off"
                  hint="Optional. If omitted, a slug is generated from the organization name."
                  label="Organization URL slug"
                  maxLength={100}
                  onChange={(event) => setOrganizationSlug(event.target.value)}
                  pattern="[a-z0-9]+(?:-[a-z0-9]+)*"
                  placeholder="example-organization"
                  value={organizationSlug}
                />
              ) : (
                <Input
                  label="Rejection reason (optional)"
                  maxLength={2000}
                  onChange={(event) => setRejectionReason(event.target.value)}
                  value={rejectionReason}
                />
              )}
              {reviewError ? (
                <div className="form-alert form-alert-error" role="alert">
                  {reviewError}
                </div>
              ) : null}
              <div className="modal-form-actions">
                <Button
                  disabled={saving}
                  onClick={() => setReviewAction('')}
                  variant="secondary"
                >
                  Back
                </Button>
                <Button
                  loading={saving}
                  type="submit"
                  variant={reviewAction === 'reject' ? 'danger' : 'primary'}
                >
                  Confirm {reviewAction}
                </Button>
              </div>
            </form>
          ) : (
            <>
              <dl className="request-details platform-request-details">
                <div>
                  <dt>Organization</dt>
                  <dd>{selectedRequest.organization_name}</dd>
                </div>
                <div>
                  <dt>Domain</dt>
                  <dd>{selectedRequest.organization_domain}</dd>
                </div>
                <div>
                  <dt>Website</dt>
                  <dd>{selectedRequest.organization_website || 'Not provided'}</dd>
                </div>
                <div>
                  <dt>Applicant profile ID</dt>
                  <dd><code className="inline-code">{selectedRequest.requested_by}</code></dd>
                </div>
                <div>
                  <dt>Submitted</dt>
                  <dd>{formatDate(selectedRequest.created_at, { dateStyle: 'medium', timeStyle: 'short' })}</dd>
                </div>
                <div>
                  <dt>Status</dt>
                  <dd><StatusBadge status={selectedRequest.status} /></dd>
                </div>
                {selectedRequest.reviewed_at ? (
                  <div>
                    <dt>Reviewed</dt>
                    <dd>{formatDate(selectedRequest.reviewed_at, { dateStyle: 'medium', timeStyle: 'short' })}</dd>
                  </div>
                ) : null}
                {selectedRequest.rejection_reason ? (
                  <div>
                    <dt>Review note</dt>
                    <dd>{selectedRequest.rejection_reason}</dd>
                  </div>
                ) : null}
              </dl>
              {selectedRequest.status === 'PENDING' ? (
                <div className="modal-form-actions">
                  <Button
                    onClick={() => setReviewAction('reject')}
                    variant="danger"
                  >
                    Reject
                  </Button>
                  <Button onClick={() => setReviewAction('approve')}>
                    Approve
                  </Button>
                </div>
              ) : (
                <div className="modal-form-actions">
                  <Button onClick={closeRequest} variant="secondary">
                    Close
                  </Button>
                </div>
              )}
            </>
          )
        ) : null}
      </Modal>
    </div>
  )
}
