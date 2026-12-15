import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { Outlet } from 'react-router-dom'
import { apiRequest } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { WorkspaceContext } from './WorkspaceContext'

export function WorkspaceProvider({ children }) {
  const { session } = useAuth()
  const userId = session?.user?.id
  const [profile, setProfile] = useState(null)
  const [organizations, setOrganizations] = useState([])
  const [capabilities, setCapabilities] = useState({
    is_platform_admin: false,
    organizations: [],
  })
  const [registrationRequests, setRegistrationRequests] = useState([])
  const [activeOrganizationId, setActiveOrganizationId] = useState('')
  const [loading, setLoading] = useState(true)
  const [verificationRequired, setVerificationRequired] = useState(false)
  const [workspaceUserId, setWorkspaceUserId] = useState(null)
  const [error, setError] = useState(null)
  const [teamMembers, setTeamMembers] = useState(null)
  const [teamLoading, setTeamLoading] = useState(false)
  const [teamError, setTeamError] = useState(null)
  const [teamOrganizationId, setTeamOrganizationId] = useState('')
  const loadVersion = useRef(0)
  const membersVersion = useRef(0)

  const storageKey = userId ? `infera.activeOrganization.${userId}` : null

  const fetchWorkspace = useCallback(async () => {
    const authStatus = await apiRequest('/auth/status')
    if (!authStatus.email_verified) {
      return { verificationRequired: true }
    }
    const [nextProfile, nextOrganizations, nextCapabilities, nextRequests] =
      await Promise.all([
      apiRequest('/profiles/me'),
      apiRequest('/organizations'),
      apiRequest('/profiles/me/capabilities'),
      apiRequest('/organization-registrations'),
    ])
    const rolesByOrganization = new Map(
      nextCapabilities.organizations.map((membership) => [
        membership.id,
        membership.role,
      ]),
    )
    const organizationsWithRoles = nextOrganizations.map((organization) => ({
      ...organization,
      role: rolesByOrganization.get(organization.id) || null,
    }))
    const storedId = storageKey
      ? window.localStorage.getItem(storageKey)
      : null
    const selectedId = organizationsWithRoles.some((item) => item.id === storedId)
      ? storedId
      : organizationsWithRoles[0]?.id || ''
    if (storageKey && selectedId) {
      window.localStorage.setItem(storageKey, selectedId)
    }
    return {
      profile: nextProfile,
      organizations: organizationsWithRoles,
      capabilities: nextCapabilities,
      registrationRequests: nextRequests,
      selectedId,
      verificationRequired: false,
    }
  }, [storageKey])

  const applyWorkspace = useCallback((result) => {
    setWorkspaceUserId(userId)
    setVerificationRequired(result.verificationRequired)
    if (result.verificationRequired) {
      setProfile(null)
      setOrganizations([])
      setCapabilities({ is_platform_admin: false, organizations: [] })
      setRegistrationRequests([])
      setActiveOrganizationId('')
      return
    }
    setProfile(result.profile)
    setOrganizations(result.organizations)
    setCapabilities(result.capabilities)
    setRegistrationRequests(result.registrationRequests)
    setActiveOrganizationId(result.selectedId)
  }, [userId])

  const refreshWorkspace = useCallback(async () => {
    const version = ++loadVersion.current
    setLoading(true)
    setError(null)
    try {
      const result = await fetchWorkspace()
      if (version === loadVersion.current) {
        applyWorkspace(result)
      }
    } catch (loadError) {
      if (version === loadVersion.current) {
        setError(loadError)
      }
    } finally {
      if (version === loadVersion.current) {
        setLoading(false)
      }
    }
  }, [applyWorkspace, fetchWorkspace])

  useEffect(() => {
    if (!userId) {
      return undefined
    }
    const version = ++loadVersion.current
    fetchWorkspace()
      .then((result) => {
        if (version === loadVersion.current) {
          applyWorkspace(result)
          setError(null)
        }
      })
      .catch((loadError) => {
        if (version === loadVersion.current) {
          setError(loadError)
        }
      })
      .finally(() => {
        if (version === loadVersion.current) {
          setLoading(false)
        }
      })
    return () => {
      loadVersion.current += 1
    }
  }, [applyWorkspace, fetchWorkspace, userId])

  const activeOrganization = organizations.find(
    (organization) => organization.id === activeOrganizationId,
  )

  const selectOrganization = useCallback(
    (organizationId) => {
      if (!organizations.some((organization) => organization.id === organizationId)) {
        return
      }
      setActiveOrganizationId(organizationId)
      if (storageKey) {
        window.localStorage.setItem(storageKey, organizationId)
      }
    },
    [organizations, storageKey],
  )

  const updateOrganization = useCallback((organization) => {
    setOrganizations((current) =>
      current.map((item) =>
        item.id === organization.id
          ? { ...organization, role: item.role }
          : item,
      ),
    )
  }, [])

  const updateProfile = useCallback((nextProfile) => {
    setProfile(nextProfile)
  }, [])

  const workspaceIsCurrent = Boolean(userId) && workspaceUserId === userId

  const refreshMembers = useCallback(
    async (organizationId = activeOrganization?.id) => {
      if (!organizationId) {
        setTeamMembers(null)
        setTeamError(null)
        setTeamOrganizationId('')
        return
      }
      if (!workspaceIsCurrent) {
        return
      }
      const organizationRole =
        capabilities.organizations.find(
          (membership) => membership.id === organizationId,
        )?.role || null
      const version = ++membersVersion.current
      setTeamOrganizationId(organizationId)
      setTeamMembers(null)
      setTeamLoading(organizationRole === 'ADMIN')
      setTeamError(null)
      if (organizationRole !== 'ADMIN') {
        return
      }
      try {
        const members = await apiRequest(
          `/organizations/${organizationId}/members`,
        )
        if (version !== membersVersion.current) {
          return
        }
        const ownMembership = members.find(
          (membership) => membership.profile.id === userId,
        )
        if (!ownMembership) {
          throw new Error('Your active organization membership was not returned.')
        }
        setTeamMembers(members)
      } catch (memberError) {
        if (version !== membersVersion.current) {
          return
        }
        setTeamMembers(null)
        setTeamError(memberError)
      } finally {
        if (version === membersVersion.current) {
          setTeamLoading(false)
        }
      }
    },
    [
      activeOrganization?.id,
      capabilities.organizations,
      userId,
      workspaceIsCurrent,
    ],
  )

  useEffect(() => {
    if (!activeOrganizationId || !userId) {
      return undefined
    }
    let active = true
    Promise.resolve().then(() => {
      if (active) {
        void refreshMembers(activeOrganizationId)
      }
    })
    return () => {
      active = false
      membersVersion.current += 1
    }
  }, [activeOrganizationId, refreshMembers, userId])

  const teamScopeIsCurrent =
    Boolean(activeOrganizationId) &&
    teamOrganizationId === activeOrganizationId
  const visibleOrganizations = useMemo(
    () => (workspaceIsCurrent ? organizations : []),
    [organizations, workspaceIsCurrent],
  )
  const visibleCapabilities = useMemo(
    () =>
      workspaceIsCurrent
        ? capabilities
        : { is_platform_admin: false, organizations: [] },
    [capabilities, workspaceIsCurrent],
  )
  const visibleRegistrationRequests = useMemo(
    () => (workspaceIsCurrent ? registrationRequests : []),
    [registrationRequests, workspaceIsCurrent],
  )
  const visibleActiveOrganization = visibleOrganizations.find(
    (organization) => organization.id === activeOrganizationId,
  )

  const value = useMemo(
    () => ({
      profile: workspaceIsCurrent ? profile : null,
      verificationRequired:
        workspaceIsCurrent && verificationRequired,
      organizations: visibleOrganizations,
      capabilities: visibleCapabilities,
      registrationRequests: visibleRegistrationRequests,
      activeOrganization: visibleActiveOrganization,
      activeOrganizationId: workspaceIsCurrent ? activeOrganizationId : '',
      loading: Boolean(userId) && (!workspaceIsCurrent || loading),
      error,
      role: visibleActiveOrganization?.role || null,
      teamMembers:
        workspaceIsCurrent && teamScopeIsCurrent ? teamMembers : null,
      teamLoading: !workspaceIsCurrent
        ? Boolean(userId)
        : teamScopeIsCurrent
        ? teamLoading
        : Boolean(activeOrganizationId),
      teamError:
        workspaceIsCurrent && teamScopeIsCurrent ? teamError : null,
      refreshWorkspace,
      refreshMembers,
      selectOrganization,
      updateOrganization,
      updateProfile,
    }),
    [
      profile,
      verificationRequired,
      visibleOrganizations,
      visibleCapabilities,
      visibleRegistrationRequests,
      visibleActiveOrganization,
      activeOrganizationId,
      loading,
      error,
      userId,
      workspaceIsCurrent,
      teamMembers,
      teamLoading,
      teamError,
      teamScopeIsCurrent,
      refreshWorkspace,
      refreshMembers,
      selectOrganization,
      updateOrganization,
      updateProfile,
    ],
  )

  return (
    <WorkspaceContext.Provider value={value}>
      {children ?? <Outlet />}
    </WorkspaceContext.Provider>
  )
}
