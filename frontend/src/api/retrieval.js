import { apiRequest } from './client'

export function inspectSemanticRetrieval(organizationId, payload) {
  return apiRequest(
    `/organizations/${organizationId}/retrieval/inspect`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}
