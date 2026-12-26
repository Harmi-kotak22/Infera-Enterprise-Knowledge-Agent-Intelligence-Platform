/* eslint-disable react-hooks/set-state-in-effect */
import { useEffect, useRef, useState } from 'react'
import { previewDocumentPdf } from '../api/documents'
import { Button, ErrorState, Modal, Skeleton } from '../components/ui'

export default function DocumentSourcePreview({
  organizationId,
  source,
  onClose,
}) {
  const [url, setUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const requestId = useRef(0)
  const documentId = source?.document_id
  const versionId = source?.document_version_id
  const title = source?.document_title || 'Document'
  const pages = source?.page_numbers || source?.source_page_numbers || []
  const firstPage = pages[0] || 1
  const pageKey = pages.join(',')

  useEffect(() => {
    if (!organizationId || !documentId || !versionId) return undefined

    const request = ++requestId.current
    let active = true
    let objectUrl = ''
    setUrl('')
    setError(null)
    setLoading(true)
    previewDocumentPdf(organizationId, documentId, versionId)
      .then(({ blob }) => {
        if (!active || request !== requestId.current) return
        objectUrl = URL.createObjectURL(blob)
        setUrl(objectUrl)
      })
      .catch((loadError) => {
        if (active && request === requestId.current) setError(loadError)
      })
      .finally(() => {
        if (active && request === requestId.current) setLoading(false)
      })

    return () => {
      active = false
      requestId.current += 1
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [documentId, organizationId, versionId])

  const [page, setPage] = useState(firstPage)
  useEffect(() => {
    setPage(firstPage)
  }, [firstPage, pageKey, source?.source_id, source?.chunk_id])

  if (!source) return null

  return (
    <Modal
      className="pdf-preview-modal assistant-source-modal"
      description={`Authorized source · version ${source.version_number ?? '—'}`}
      onClose={onClose}
      open
      title={title}
    >
      <div className="assistant-source-preview">
        <div className="assistant-source-preview-toolbar">
          <span>
            Version {source.version_number ?? '—'}
            {pages.length ? ` · ${pages.length} cited page${pages.length === 1 ? '' : 's'}` : ''}
          </span>
          {pages.length > 1 ? (
            <div aria-label="Cited PDF pages" className="assistant-page-picker">
              {pages.map((pageNumber) => (
                <Button
                  aria-pressed={page === pageNumber}
                  key={pageNumber}
                  onClick={() => setPage(pageNumber)}
                  size="small"
                  variant={page === pageNumber ? 'primary' : 'secondary'}
                >
                  Page {pageNumber}
                </Button>
              ))}
            </div>
          ) : pages.length === 1 ? (
            <span>Page {pages[0]}</span>
          ) : (
            <span>Page number unavailable</span>
          )}
        </div>
        {loading ? <Skeleton height="65vh" /> : null}
        {error ? (
          <ErrorState
            message="This source may have been archived, deleted, or access may have changed."
            title="The authorized PDF source is unavailable"
          />
        ) : null}
        {url ? (
          <iframe
            className="pdf-preview-frame"
            src={`${url}#page=${page}`}
            title={`${title}, version ${source.version_number ?? '—'}, page ${page}`}
          />
        ) : null}
      </div>
    </Modal>
  )
}
