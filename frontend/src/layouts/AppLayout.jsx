import {
  Activity,
  Bot,
  ChevronDown,
  ChevronRight,
  Clock3,
  Database,
  Files,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  PanelLeftClose,
  Search,
  ShieldCheck,
  Settings,
  UserRound,
  UsersRound,
  X,
} from 'lucide-react'
import { useState } from 'react'
import {
  Link,
  NavLink,
  Outlet,
  useLocation,
  useNavigate,
} from 'react-router-dom'
import {
  Avatar,
  Badge,
  Button,
  Dropdown,
  Select,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useAuth } from '../auth/AuthContext'
import { useWorkspace } from '../workspace/useWorkspace'

const activeNavigation = [
  { label: 'Overview', path: '/overview', icon: LayoutDashboard },
  { label: 'Document Library', path: '/documents', icon: Files },
  { label: 'Team Members', path: '/team', icon: UsersRound },
  { label: 'Organization Settings', path: '/organization', icon: Settings },
  { label: 'My Profile', path: '/profile', icon: UserRound },
]

const futureNavigation = [
  { label: 'Evaluation Lab', icon: FlaskConical },
  { label: 'AI Agents', icon: Bot },
]

const pageTitles = {
  '/platform': 'Platform administration',
  '/overview': 'Overview',
  '/assistant': 'AI Assistant',
  '/documents': 'Document Library',
  '/retrieval-lab': 'Retrieval Lab',
  '/team': 'Team Members',
  '/organization': 'Organization Settings',
  '/profile': 'My Profile',
  '/indexing': 'Indexing overview',
  '/indexing/configurations': 'Indexing configurations',
  '/indexing/runs': 'Indexing runs',
}

function Brand() {
  return (
    <Link aria-label="Infera workspace" className="brand-lockup sidebar-brand" to="/workspace">
      <span className="brand-mark">
        <Network aria-hidden="true" size={19} />
      </span>
      <span className="brand-name">infera</span>
    </Link>
  )
}

function Sidebar({
  collapsed,
  mobileOpen,
  onNavigate,
  isPlatformAdmin,
  hasRegistrationRequests,
  role,
}) {
  return (
    <>
      {mobileOpen ? (
        <button
          aria-label="Close navigation"
          className="sidebar-backdrop"
          onClick={onNavigate}
          type="button"
        />
      ) : null}
      <aside
        className={`sidebar${collapsed ? ' sidebar-collapsed' : ''}${mobileOpen ? ' sidebar-mobile-open' : ''}`}
      >
        <div className="sidebar-top">
          <Brand />
          <button
            aria-label="Close navigation"
            className="icon-button mobile-sidebar-close"
            onClick={onNavigate}
            type="button"
          >
            <X aria-hidden="true" size={18} />
          </button>
        </div>
        <div className="sidebar-section-label">Workspace</div>
        <nav aria-label="Main navigation" className="sidebar-navigation">
          {activeNavigation.slice(0, 1).map((item) => (
            <NavItem key={item.path} item={item} onNavigate={onNavigate} />
          ))}
          <div className="sidebar-section-label sidebar-section-spaced">
            Knowledge
          </div>
          {role === 'ADMIN' ? (
            <>
              <NavItem item={{ label: 'Indexing Overview', path: '/indexing', icon: Database }} onNavigate={onNavigate} />
              <NavItem item={{ label: 'Indexing Configurations', path: '/indexing/configurations', icon: Settings }} onNavigate={onNavigate} />
              <NavItem item={{ label: 'Indexing Runs', path: '/indexing/runs', icon: Activity }} onNavigate={onNavigate} />
            </>
          ) : null}
          {role ? (
            <NavItem
              item={{ label: 'AI Assistant', path: '/assistant', icon: Bot }}
              onNavigate={onNavigate}
            />
          ) : null}
          {role === 'ADMIN' ? (
            <NavItem
              item={{ label: 'Retrieval Lab', path: '/retrieval-lab', icon: Search }}
              onNavigate={onNavigate}
            />
          ) : null}
          {futureNavigation.map((item) => {
            const Icon = item.icon
            return (
              <button
                aria-disabled="true"
                aria-label={`${item.label}, coming soon`}
                className="sidebar-link sidebar-link-disabled"
                disabled
                key={item.label}
                title="Coming soon"
                type="button"
              >
                <Icon aria-hidden="true" size={18} />
                <span className="sidebar-link-text">{item.label}</span>
                <span className="coming-soon-label">Soon</span>
              </button>
            )
          })}
          <div className="sidebar-section-label sidebar-section-spaced">Manage</div>
          {activeNavigation.slice(1).map((item) => (
            <NavItem key={item.path} item={item} onNavigate={onNavigate} />
          ))}
          {isPlatformAdmin ? (
            <NavItem
              item={{
                label: 'Platform administration',
                path: '/platform',
                icon: ShieldCheck,
              }}
              onNavigate={onNavigate}
            />
          ) : null}
          {hasRegistrationRequests ? (
            <NavItem
              item={{
                label: 'Registration status',
                path: '/registration-status',
                icon: Clock3,
              }}
              onNavigate={onNavigate}
            />
          ) : null}
        </nav>
        <div className="sidebar-footer">
          <span className="sidebar-footer-mark">
            <Network aria-hidden="true" size={16} />
          </span>
          <span className="sidebar-footer-text">Private knowledge. Clear decisions.</span>
        </div>
      </aside>
    </>
  )
}

function NavItem({ item, onNavigate }) {
  const Icon = item.icon
  return (
    <NavLink
      aria-label={item.label}
      className={({ isActive }) => `sidebar-link${isActive ? ' sidebar-link-active' : ''}`}
      end={item.path === '/indexing'}
      onClick={onNavigate}
      to={item.path}
    >
      <Icon aria-hidden="true" size={18} />
      <span className="sidebar-link-text">{item.label}</span>
    </NavLink>
  )
}

export default function AppLayout() {
  const { session, user, signOut } = useAuth()
  const {
    activeOrganization,
    organizations,
    capabilities,
    registrationRequests,
    profile,
    role,
    selectOrganization,
  } = useWorkspace()
  const [collapsed, setCollapsed] = useState(false)
  const [mobileOpen, setMobileOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const location = useLocation()
  const navigate = useNavigate()
  const notify = useToast()
  const title = pageTitles[location.pathname] ||
    (location.pathname.startsWith('/indexing/runs/')
      ? 'Indexing run details'
      : location.pathname.startsWith('/assistant/')
        ? 'AI Assistant'
        : 'Overview')
  const displayName = profile?.display_name || user?.email || 'Account'
  const email = session?.user?.email || user?.email

  async function handleSignOut() {
    setSigningOut(true)
    try {
      await signOut()
      navigate('/login', { replace: true })
    } catch (error) {
      notify(error.message, 'error')
      setSigningOut(false)
    }
  }

  function closeMobileNavigation() {
    setMobileOpen(false)
  }

  return (
    <div className={`app-shell${collapsed ? ' app-shell-collapsed' : ''}`}>
      <Sidebar
        collapsed={collapsed}
        hasRegistrationRequests={registrationRequests.length > 0}
        isPlatformAdmin={capabilities.is_platform_admin}
        mobileOpen={mobileOpen}
        onNavigate={closeMobileNavigation}
        role={role}
      />
      <div className="app-main">
        <header className="topbar">
          <div className="topbar-leading">
            <button
              aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'}
              className="icon-button mobile-menu-button"
              onClick={() => setMobileOpen((open) => !open)}
              type="button"
            >
              <Menu aria-hidden="true" size={19} />
            </button>
            <button
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              className="icon-button collapse-button"
              onClick={() => setCollapsed((value) => !value)}
              type="button"
            >
              {collapsed ? (
                <ChevronRight aria-hidden="true" size={18} />
              ) : (
                <PanelLeftClose aria-hidden="true" size={18} />
              )}
            </button>
            <div className="topbar-title">
              <span className="topbar-kicker">
                {location.pathname === '/platform' ? 'Platform' : 'Workspace'}
              </span>
              <h1>{title}</h1>
            </div>
          </div>
          <div className="topbar-actions">
            {organizations.length > 0 ? (
              <div className="organization-picker">
                <Select
                  aria-label="Select organization"
                  className="organization-select-field"
                  onChange={(event) => selectOrganization(event.target.value)}
                  value={activeOrganization?.id || ''}
                >
                  {organizations.map((organization) => (
                    <option key={organization.id} value={organization.id}>
                      {organization.name}
                    </option>
                  ))}
                </Select>
                <ChevronDown aria-hidden="true" className="organization-chevron" size={14} />
              </div>
            ) : null}
            {role ? (
              <Badge variant={role === 'ADMIN' ? 'purple' : 'neutral'}>
                {role === 'ADMIN' ? 'Admin' : 'Member'}
              </Badge>
            ) : null}
            <Dropdown
              trigger={
                <span className="profile-menu-trigger">
                  <Avatar email={email} name={displayName} />
                  <span className="profile-menu-copy">
                    <strong>{displayName}</strong>
                    <small>{email}</small>
                  </span>
                  <ChevronDown aria-hidden="true" size={15} />
                </span>
              }
            >
              <div className="dropdown-user">
                <strong>{displayName}</strong>
                <span>{email}</span>
                {role ? (
                  <Badge
                    className="dropdown-role-badge"
                    variant={role === 'ADMIN' ? 'purple' : 'neutral'}
                  >
                    {role === 'ADMIN' ? 'Administrator' : 'Member'}
                  </Badge>
                ) : null}
              </div>
              <Link className="dropdown-item" to="/profile">
                <UserRound aria-hidden="true" size={16} />
                My profile
              </Link>
              <Button
                className="dropdown-item dropdown-logout"
                loading={signingOut}
                onClick={handleSignOut}
                variant="ghost"
              >
                <LogOut aria-hidden="true" size={16} />
                Sign out
              </Button>
            </Dropdown>
          </div>
        </header>
        <main className="content-area">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
