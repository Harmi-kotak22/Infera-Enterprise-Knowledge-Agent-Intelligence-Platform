import { supabase } from '../auth/supabase'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, '')

export class ApiError extends Error {
  constructor(message, status, details) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.details = details
  }
}

function validationMessage(details) {
  if (!Array.isArray(details)) {
    return typeof details === 'string' ? details : null
  }
  return details
    .map((item) => {
      const location = Array.isArray(item.loc) ? item.loc.slice(1).join('.') : ''
      return location ? `${location}: ${item.msg}` : item.msg
    })
    .join(' · ')
}

function responseMessage(body, status) {
  const detail = body?.detail ?? body?.message ?? body?.msg
  return (
    validationMessage(detail) ||
    (status === 401
      ? 'Your session has expired. Please sign in again.'
      : status === 403
        ? 'You do not have permission to perform this action.'
        : status === 404
          ? 'The requested record could not be found.'
          : status === 409
            ? 'This change conflicts with existing data.'
            : `The request failed (${status}).`)
  )
}

async function getAccessToken() {
  if (!supabase) {
    throw new Error(
      'Authentication is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY.',
    )
  }

  const { data, error } = await supabase.auth.getSession()
  if (error) {
    throw new Error(error.message)
  }
  if (!data.session?.access_token) {
    throw new ApiError('Please sign in to continue.', 401)
  }
  return data.session.access_token
}

async function sendRequest(path, options, accessToken) {
  if (!API_BASE_URL) {
    throw new Error('Set VITE_API_BASE_URL to connect to the Infera API.')
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: {
        Accept: options.responseType === 'blob' ? '*/*' : 'application/json',
        ...(
          options.body &&
          !(options.body instanceof FormData) &&
          !options.headers?.['Content-Type']
            ? { 'Content-Type': 'application/json' }
            : {}
        ),
        ...options.headers,
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
    })
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'Could not reach the Infera API. Check the API URL and that the backend is running.',
        { cause: error },
      )
    }
    throw error
  }

  if (options.responseType === 'blob') {
    if (!response.ok) {
      const body = await response.json().catch(() => null)
      throw new ApiError(
        responseMessage(body, response.status),
        response.status,
        body?.detail,
      )
    }
    return {
      blob: await response.blob(),
      response,
    }
  }

  const body =
    response.status === 204
      ? null
      : await response.json().catch(() => null)

  if (!response.ok) {
    throw new ApiError(
      responseMessage(body, response.status),
      response.status,
      body?.detail,
    )
  }
  return body
}

export async function apiRequest(path, options = {}) {
  const accessToken = await getAccessToken()
  let response
  try {
    response = await sendRequest(path, options, accessToken)
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401 || !supabase) {
      throw error
    }
    const { data, error: refreshError } = await supabase.auth.refreshSession()
    if (refreshError || !data.session?.access_token) {
      throw error
    }
    response = await sendRequest(path, options, data.session.access_token)
  }
  return response
}

export async function publicApiRequest(path, options = {}) {
  return sendRequest(path, options, null)
}
