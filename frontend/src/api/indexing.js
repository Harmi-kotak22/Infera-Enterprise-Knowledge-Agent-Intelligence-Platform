import { apiRequest } from './client'

const organizationPath = (organizationId) =>
  `/organizations/${organizationId}`

export function listIndexingConfigurations(organizationId) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-configurations`,
  )
}

export function getIndexingConfiguration(organizationId, configurationId) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-configurations/${configurationId}`,
  )
}

export function createIndexingConfiguration(organizationId, payload) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-configurations`,
    { method: 'POST', body: JSON.stringify(payload) },
  )
}

export function updateIndexingConfiguration(
  organizationId,
  configurationId,
  payload,
) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-configurations/${configurationId}`,
    { method: 'PATCH', body: JSON.stringify(payload) },
  )
}

export function setDefaultIndexingConfiguration(
  organizationId,
  configurationId,
) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-configurations/${configurationId}/default`,
    { method: 'PUT' },
  )
}

export function getIndexingSummary(organizationId) {
  return apiRequest(`${organizationPath(organizationId)}/indexing-runs/summary`)
}

export function listIndexingRuns(organizationId, params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  })
  const query = search.toString()
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs${query ? `?${query}` : ''}`,
  )
}

export function getIndexingRun(organizationId, runId) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/${runId}`,
  )
}

export function createIndexingRun(organizationId, payload) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs`,
    { method: 'POST', body: JSON.stringify(payload) },
  )
}

export function createBatchIndexingRun(organizationId, payload) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/batch`,
    { method: 'POST', body: JSON.stringify(payload) },
  )
}

export function retryIndexingRun(organizationId, runId) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/${runId}/retry`,
    { method: 'POST' },
  )
}

export async function retryCompatibleFailedIndexing(
  organizationId,
  documentVersionId,
) {
  const [configurations, firstPage] = await Promise.all([
    listIndexingConfigurations(organizationId),
    listIndexingRuns(organizationId, {
      page: 1,
      page_size: 100,
      status: 'FAILED',
      document_version_id: documentVersionId,
    }),
  ])
  const currentDefault = configurations.find((configuration) => configuration.is_default)
  if (!currentDefault) {
    throw new Error('This organization does not have a default indexing configuration.')
  }
  const isCompatible = (run) => {
    const snapshot = run.configuration_snapshot
    return run.configuration_id === currentDefault.id &&
      snapshot.chunking_strategy === currentDefault.chunking_strategy &&
      snapshot.chunk_size === currentDefault.chunk_size &&
      snapshot.chunk_overlap === currentDefault.chunk_overlap &&
      snapshot.embedding_model === currentDefault.embedding_model &&
      snapshot.embedding_dimensions === currentDefault.embedding_dimensions &&
      snapshot.preprocessing_version === currentDefault.preprocessing_version
  }
  let compatibleRun = firstPage.items.find(isCompatible)
  for (let page = 2; !compatibleRun && page <= firstPage.pages; page += 1) {
    const result = await listIndexingRuns(organizationId, {
      page,
      page_size: 100,
      status: 'FAILED',
      document_version_id: documentVersionId,
    })
    compatibleRun = result.items.find(isCompatible)
  }
  if (!compatibleRun) {
    throw new Error(
      'No failed run matches the current default configuration. Queue a new run to index this version with the current default.',
    )
  }
  return retryIndexingRun(organizationId, compatibleRun.id)
}

export function cancelIndexingRun(organizationId, runId) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/${runId}/cancel`,
    { method: 'POST' },
  )
}

export function listIndexedPages(organizationId, runId, page = 1, pageSize = 20) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/${runId}/pages?${query}`,
  )
}

export function listIndexedChunks(
  organizationId,
  runId,
  page = 1,
  pageSize = 20,
) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/${runId}/chunks?${query}`,
  )
}

export function getIndexedChunk(organizationId, runId, chunkId) {
  return apiRequest(
    `${organizationPath(organizationId)}/indexing-runs/${runId}/chunks/${chunkId}`,
  )
}
