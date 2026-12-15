import { listDocuments, listVersions } from './documents'

async function loadAllDocumentPages(organizationId) {
  const documents = []
  for (const lifecycleStatus of ['ACTIVE', 'ARCHIVED']) {
    let page = 1
    let pages = 1
    while (page <= pages) {
      const result = await listDocuments(organizationId, {
        page,
        page_size: 100,
        lifecycle_status: lifecycleStatus,
      })
      documents.push(...result.items)
      pages = result.pages
      page += 1
    }
  }
  return documents
}

export async function resolveRunDocuments(
  organizationId,
  runs,
  knownDocuments = new Map(),
) {
  const resolved = new Map(knownDocuments)
  const wanted = new Set(
    runs
      .map((run) => run.document_version_id)
      .filter((versionId) => !resolved.has(versionId)),
  )
  if (!wanted.size) return resolved

  const documents = await loadAllDocumentPages(organizationId)
  let nextIndex = 0
  const workers = Array.from({ length: Math.min(6, documents.length) }, async () => {
    while (nextIndex < documents.length && wanted.size) {
      const document = documents[nextIndex]
      nextIndex += 1
      const current = document.current_version
      if (current && wanted.has(current.id)) {
        resolved.set(current.id, { document, version: current })
        wanted.delete(current.id)
        continue
      }

      let page = 1
      let pages = 1
      while (page <= pages && wanted.size) {
        const result = await listVersions(organizationId, document.id, page, 100)
        const match = result.items.find((version) => wanted.has(version.id))
        if (match) {
          resolved.set(match.id, { document, version: match })
          wanted.delete(match.id)
        }
        pages = result.pages
        page += 1
      }
    }
  })
  await Promise.all(workers)
  return resolved
}
