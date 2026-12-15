import { useEffect, useMemo, useState } from 'react'
import { AuthContext } from './AuthContext'
import { supabase, supabaseConfigured } from './supabase'

function requireSupabaseClient() {
  if (!supabase) {
    throw new Error(
      'Authentication is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY.',
    )
  }
  return supabase
}

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(supabaseConfigured)

  useEffect(() => {
    if (!supabase) {
      return undefined
    }

    let active = true
    let authEventVersion = 0
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      authEventVersion += 1
      setSession(nextSession)
      setLoading(false)
    })
    const initialVersion = authEventVersion

    supabase.auth.getSession().then(({ data, error }) => {
      if (!active || authEventVersion !== initialVersion) {
        return
      }
      if (error) {
        setSession(null)
      } else {
        setSession(data.session)
      }
      setLoading(false)
    })

    return () => {
      active = false
      subscription.unsubscribe()
    }
  }, [])

  const value = useMemo(
    () => ({
      session,
      user: session?.user ?? null,
      loading,
      configured: supabaseConfigured,
      async signIn(email, password) {
        const client = requireSupabaseClient()
        const { data, error } = await client.auth.signInWithPassword({
          email,
          password,
        })
        if (error) {
          throw error
        }
        setSession(data.session)
        return data
      },
      async signUp(email, password, displayName, emailRedirectTo) {
        const client = requireSupabaseClient()
        const { data, error } = await client.auth.signUp({
          email,
          password,
          options: {
            data: { display_name: displayName },
            ...(emailRedirectTo ? { emailRedirectTo } : {}),
          },
        })
        if (error) {
          throw error
        }
        if (data.session) {
          setSession(data.session)
        }
        return data
      },
      async resendSignupConfirmation(email, emailRedirectTo) {
        const client = requireSupabaseClient()
        const { error } = await client.auth.resend({
          type: 'signup',
          email,
          ...(emailRedirectTo
            ? { options: { emailRedirectTo } }
            : {}),
        })
        if (error) {
          throw error
        }
      },
      async signOut() {
        const client = requireSupabaseClient()
        const { error } = await client.auth.signOut()
        if (error) {
          throw error
        }
        setSession(null)
      },
    }),
    [loading, session],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
