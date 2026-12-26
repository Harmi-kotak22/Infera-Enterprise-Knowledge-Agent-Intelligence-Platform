import { apiRequest } from './client'

export const documentBasePath = (organizationId) =>
  `/organizations/${organizationId}/documents`

export function listDocuments(organizationId, params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  })
  const query = search.toString()
  return apiRequest(
    `${documentBasePath(organizationId)}${query ? `?${query}` : ''}`,
  )
}

export async function listAllActiveDocuments(organizationId) {
  const firstPage = await listDocuments(organizationId, {
    page: 1,
    page_size: 100,
    lifecycle_status: 'ACTIVE',
  })
  if (firstPage.pages <= 1) return firstPage.items

  const remainingPages = await Promise.all(
    Array.from({ length: firstPage.pages - 1 }, (_, index) =>
      listDocuments(organizationId, {
        page: index + 2,
        page_size: 100,
        lifecycle_status: 'ACTIVE',
      }),
    ),
  )
  return [
    ...firstPage.items,
    ...remainingPages.flatMap((page) => page.items),
  ]
}

export function getDocumentSummary(organizationId) {
  return apiRequest(`${documentBasePath(organizationId)}/summary`)
}

export function getDocument(organizationId, documentId) {
  return apiRequest(`${documentBasePath(organizationId)}/${documentId}`)
}

export function updateDocumentMetadata(organizationId, documentId, payload) {
  return apiRequest(`${documentBasePath(organizationId)}/${documentId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function uploadSingleDocument(organizationId, file, metadata) {
  const form = new FormData()
  form.append('files', file)
  form.append('metadata', JSON.stringify(metadata))
  return apiRequest(`${documentBasePath(organizationId)}/upload`, {
    method: 'POST',
    body: form,
  })
}

export function uploadBatchDocuments(organizationId, entries) {
  const form = new FormData()
  const metadata = entries.map((entry) => entry.metadata)
  entries.forEach((entry) => form.append('files', entry.file))
  form.append('metadata', JSON.stringify(metadata))
  return apiRequest(`${documentBasePath(organizationId)}/upload/batch`, {
    method: 'POST',
    body: form,
  })
}

export function listVersions(organizationId, documentId, page = 1, pageSize = 20) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/versions?page=${page}&page_size=${pageSize}`,
  )
}

export function getVersion(organizationId, documentId, versionId) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/versions/${versionId}`,
  )
}

export function uploadNewVersion(
  organizationId,
  documentId,
  file,
  changeNotes,
) {
  const form = new FormData()
  form.append('file', file)
  if (changeNotes?.trim()) {
    form.append('change_notes', changeNotes.trim())
  }
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/versions`,
    {
      method: 'POST',
      body: form,
    },
  )
}

export function getDocumentPermissions(organizationId, documentId) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/permissions`,
  )
}

export function updateDocumentPermissions(
  organizationId,
  documentId,
  payload,
) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/permissions`,
    {
      method: 'PATCH',
      body: JSON.stringify(payload),
    },
  )
}

export function archiveDocument(organizationId, documentId) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/archive`,
    { method: 'POST' },
  )
}

export function restoreDocument(organizationId, documentId) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/restore`,
    { method: 'POST' },
  )
}

export function deleteDocument(organizationId, documentId, confirmation) {
  return apiRequest(`${documentBasePath(organizationId)}/${documentId}`, {
    method: 'DELETE',
    body: JSON.stringify({ confirmation }),
  })
}

export function retryDocumentDeletion(organizationId, documentId) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/retry-deletion`,
    { method: 'POST' },
  )
}

export function listPendingDeletions(
  organizationId,
  page = 1,
  pageSize = 20,
) {
  return apiRequest(
    `${documentBasePath(organizationId)}/deletion-pending?page=${page}&page_size=${pageSize}`,
  )
}

export function listDocumentActivity(
  organizationId,
  documentId,
  page = 1,
  pageSize = 20,
) {
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}/activities?page=${page}&page_size=${pageSize}`,
  )
}

export function downloadDocumentPdf(
  organizationId,
  documentId,
  versionId,
  filename,
) {
  const versionPath = versionId
    ? `/versions/${versionId}/download`
    : '/download'
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}${versionPath}`,
    { responseType: 'blob' },
  ).then(({ blob, response }) => {
    const disposition = response.headers.get('Content-Disposition')
    const match = disposition?.match(/filename="?([^";]+)"?/i)
    const resolvedFilename =
      match?.[1]?.trim() || filename || 'document.pdf'
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = resolvedFilename
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  })
}

export function previewDocumentPdf(organizationId, documentId, versionId) {
  const versionPath = versionId
    ? `/versions/${versionId}/preview`
    : '/preview'
  return apiRequest(
    `${documentBasePath(organizationId)}/${documentId}${versionPath}`,
    { responseType: 'blob' },
  )
}
