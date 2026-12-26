/* eslint-disable react-hooks/set-state-in-effect */
import { defaultSchema } from 'rehype-sanitize'
import rehypeSanitize from 'rehype-sanitize'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  Bot,
  ChevronDown,
  ChevronRight,
  Clipboard,
  FileText,
  LoaderCircle,
  MessageSquareText,
  MoreHorizontal,
  Pencil,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  createConversation,
  deleteConversation,
  getConversation,
  getMessageCitations,
  listConversations,
  renameConversation,
  sendConversationMessage,
} from '../api/conversations'
import { ApiError } from '../api/client'
import { listAllActiveDocuments } from '../api/documents'
import DocumentSourcePreview from '../assistant/DocumentSourcePreview'
import {
  Badge,
  Button,
  ErrorState,
  Input,
  Modal,
  Skeleton,
} from '../components/ui'
import { useToast } from '../components/useToast'
import { useWorkspace } from '../workspace/useWorkspace'

const PAGE_SIZE = 20
const MAX_MESSAGE_CHARACTERS = 4000
const STATUS_COPY = {
  ANSWERED: 'Grounded answer',
  INSUFFICIENT_EVIDENCE: 'Not enough evidence',
  CLARIFICATION_NEEDED: 'Clarification needed',
  CONFLICTING_EVIDENCE: 'Conflicting sources',
}
const MARKDOWN_SCHEMA = {
  ...defaultSchema,
  protocols: {
    ...defaultSchema.protocols,
    href: [...(defaultSchema.protocols?.href || []), 'citation'],
  },
}

function scopeKey(organizationId, conversationId) {
  return `${organizationId || ''}:${conversationId || 'draft'}`
}

function formatActivity(value) {
  if (!value) return 'No messages yet'
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function friendlyError(error) {
  const code =
    error?.details && typeof error.details === 'object'
      ? error.details.code
      : null
  const messages = {
    GENERATION_DISABLED:
      'Answer generation is currently disabled by the administrator.',
    GENERATION_NOT_CONFIGURED:
      'Answer generation has not been configured by the administrator.',
    GENERATION_RATE_LIMITED:
      'The answer service is busy. Please wait a moment and try again.',
    GENERATION_TIMEOUT:
      'The answer service took too long to respond. Please try again.',
    GENERATION_PROVIDER_UNAVAILABLE:
      'The answer service is temporarily unavailable.',
    DOCUMENT_ACCESS_CHANGED:
      'Your access to one or more selected sources changed. Review the document scope and try again.',
    CONVERSATION_MESSAGE_PROCESSING:
      'This conversation is still processing another message.',
    MESSAGE_ALREADY_PROCESSING:
      'This message is already being processed.',
    INVALID_GENERATION_RESPONSE:
      'The generated response could not be validated. Please try again.',
  }
  if (messages[code]) return messages[code]
  if (error?.status === 401) return 'Your session expired. Sign in again to continue.'
  if (error?.status === 403) return 'You no longer have access to this conversation or source.'
  if (error?.status === 404) return 'This conversation or source is no longer available.'
  if (error?.status === 422) return 'Check the message and selected documents, then try again.'
  if (error?.status === 429) return 'The answer service is busy. Please try again shortly.'
  if (error?.status === 502 || error?.status === 503 || error?.status === 504) {
    return 'The answer service could not complete this request. Your message is still available to retry.'
  }
  return error?.message || 'The request could not be completed. Please try again.'
}

function DocumentScope({
  documents,
  loading,
  error,
  selectedIds,
  onChange,
}) {
  const [search, setSearch] = useState('')
  const visibleDocuments = documents.filter((document) =>
    document.title.toLowerCase().includes(search.trim().toLowerCase()),
  )
  const selectedCount = selectedIds.length

  return (
    <details className="assistant-scope">
      <summary>
        <FileText aria-hidden="true" size={15} />
        <span>
          {selectedCount ? `${selectedCount} selected document${selectedCount === 1 ? '' : 's'}` : 'All accessible documents'}
        </span>
        <ChevronDown aria-hidden="true" size={14} />
      </summary>
      <div className="assistant-scope-panel">
        <div className="assistant-scope-heading">
          <div>
            <strong>Search scope</strong>
            <small>Only documents you can access are listed.</small>
          </div>
          {selectedCount ? (
            <Button onClick={() => onChange([])} size="small" variant="ghost">
              Reset to all
            </Button>
          ) : null}
        </div>
        <Input
          aria-label="Search accessible documents"
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search documents"
          value={search}
        />
        {error ? (
          <p className="assistant-scope-empty assistant-scope-load-error">
            {friendlyError(error)}
          </p>
        ) : null}
        <div className="assistant-scope-list">
          {loading ? (
            <Skeleton height="42px" />
          ) : visibleDocuments.length ? (
            visibleDocuments.map((document) => {
              const status = document.current_version?.processing_status
              const ready = status === 'READY'
              const checked = selectedIds.includes(document.id)
              return (
                <label
                  className={`assistant-scope-option${ready ? '' : ' assistant-scope-option-disabled'}`}
                  key={document.id}
                >
                  <input
                    checked={checked}
                    disabled={!ready || (!checked && selectedIds.length >= 100)}
                    onChange={(event) => {
                      onChange(
                        event.target.checked
                          ? [...selectedIds, document.id]
                          : selectedIds.filter((id) => id !== document.id),
                      )
                    }}
                    type="checkbox"
                  />
                  <span className="assistant-scope-document">
                    <strong>{document.title}</strong>
                    <small>
                      {ready
                        ? `Version ${document.current_version.version_number} · ready`
                        : status
                          ? `Version ${document.current_version?.version_number ?? '—'} · ${status.toLowerCase()}`
                          : 'No current indexed version'}
                    </small>
                  </span>
                  <Badge variant={ready ? 'success' : 'warning'}>
                    {ready ? 'Ready' : status || 'Unavailable'}
                  </Badge>
                </label>
              )
            })
          ) : (
            <p className="assistant-scope-empty">
              {documents.length
                ? 'No accessible documents match your search.'
                : 'No active accessible documents are available.'}
            </p>
          )}
        </div>
        <p className="assistant-scope-note">
          Documents not ready for retrieval cannot be selected. With no
          selection, the assistant searches all authorized documents.
        </p>
      </div>
    </details>
  )
}

function transformCitationReferences(text, citationMap) {
  return (text || '').replace(
    /\[(SOURCE_[1-9]\d*)\]/g,
    (reference, sourceId) =>
      citationMap.has(sourceId)
        ? `[${sourceId}](citation:${sourceId})`
        : reference,
  )
}

function MarkdownAnswer({ content, citations, onOpenCitation }) {
  const citationMap = useMemo(
    () => new Map(citations.map((citation) => [citation.source_id, citation])),
    [citations],
  )
  return (
    <div className="assistant-markdown">
      <ReactMarkdown
        components={{
          a: ({ href, children, ...props }) => {
            if (href?.startsWith('citation:')) {
              const source = citationMap.get(href.slice('citation:'.length))
              return source ? (
                <button
                  className="assistant-inline-citation"
                  onClick={(event) => {
                    event.preventDefault()
                    event.stopPropagation()
                    onOpenCitation(source)
                  }}
                  type="button"
                >
                  {children}
                </button>
              ) : (
                <>{children}</>
              )
            }
            if (!/^https?:\/\//i.test(href || '')) {
              return <>{children}</>
            }
            return (
              <a
                href={href}
                rel="noopener noreferrer"
                target="_blank"
                {...props}
              >
                {children}
              </a>
            )
          },
          table: ({ children, ...props }) => (
            <div className="assistant-markdown-table">
              <table {...props}>{children}</table>
            </div>
          ),
          pre: ({ children, ...props }) => (
            <pre className="assistant-code-block" {...props}>
              {children}
            </pre>
          ),
        }}
        rehypePlugins={[[rehypeSanitize, MARKDOWN_SCHEMA]]}
        remarkPlugins={[remarkGfm]}
      >
        {transformCitationReferences(content, citationMap)}
      </ReactMarkdown>
    </div>
  )
}

function CitationCards({ citations, onOpenCitation }) {
  if (!citations.length) return null
  return (
    <div className="assistant-citations">
      <strong>Sources</strong>
      <div className="assistant-citation-list">
        {citations.map((citation) => (
          <button
            className="assistant-citation-card"
            key={citation.source_id}
            onClick={(event) => {
              event.preventDefault()
              event.stopPropagation()
              onOpenCitation(citation)
            }}
            type="button"
          >
            <span className="assistant-citation-number">
              {citation.source_id.replace('SOURCE_', '')}
            </span>
            <span className="assistant-citation-copy">
              <strong>{citation.document_title}</strong>
              <small>
                Version {citation.version_number}
                {citation.page_numbers?.length
                  ? ` · page${citation.page_numbers.length === 1 ? '' : 's'} ${citation.page_numbers.join(', ')}`
                  : ''}
              </small>
            </span>
            <ChevronRight aria-hidden="true" size={15} />
          </button>
        ))}
      </div>
    </div>
  )
}

function Message({
  message,
  onOpenCitation,
  onCopy,
}) {
  const isAssistant = message.role === 'ASSISTANT'
  const status = message.answer_status
  if (message.content_suppressed) {
    return (
      <article className="assistant-message assistant-message-assistant">
        <div className="assistant-message-avatar"><ShieldCheck size={16} /></div>
        <div className="assistant-message-body">
          <span className="assistant-message-author">Infera Assistant</span>
          <p className="assistant-redacted-message">
            This answer is hidden because access to one or more sources changed.
            Ask again to use currently authorized evidence.
          </p>
        </div>
      </article>
    )
  }

  return (
    <article
      className={`assistant-message${isAssistant ? ' assistant-message-assistant' : ' assistant-message-user'}`}
    >
      {isAssistant ? (
        <div className="assistant-message-avatar"><Bot size={16} /></div>
      ) : null}
      <div className="assistant-message-body">
        <div className="assistant-message-meta">
          <span className="assistant-message-author">
            {isAssistant ? 'Infera Assistant' : 'You'}
          </span>
          <time dateTime={message.created_at}>
            {formatActivity(message.created_at)}
          </time>
        </div>
        {message.status === 'PROCESSING' ? (
          <p className="assistant-processing-label">
            <LoaderCircle aria-hidden="true" size={15} />
            Preparing a grounded response…
          </p>
        ) : message.status === 'FAILED' ? (
          <div className="assistant-failure-inline" role="status">
            <span>Generation failed. Your question is saved in this conversation.</span>
          </div>
        ) : isAssistant ? (
          <>
            {status ? (
              <Badge
                className="assistant-answer-status"
                variant={
                  status === 'ANSWERED'
                    ? 'success'
                    : status === 'CONFLICTING_EVIDENCE'
                      ? 'warning'
                      : 'neutral'
                }
              >
                {STATUS_COPY[status] || status}
              </Badge>
            ) : null}
            <MarkdownAnswer
              citations={message.citations || []}
              content={message.content || ''}
              onOpenCitation={(citation) =>
                onOpenCitation(message.id, citation)
              }
            />
            <CitationCards
              citations={message.citations || []}
              onOpenCitation={(citation) =>
                onOpenCitation(message.id, citation)
              }
            />
            {message.content ? (
              <div className="assistant-message-actions">
                <button
                  aria-label="Copy answer"
                  className="assistant-copy-button"
                  onClick={() => onCopy(message.content)}
                  type="button"
                >
                  <Clipboard aria-hidden="true" size={14} />
                  Copy answer
                </button>
              </div>
            ) : null}
          </>
        ) : (
          <p className="assistant-user-content">{message.content}</p>
        )}
      </div>
    </article>
  )
}

function ConversationListItem({
  conversation,
  active,
  onSelect,
  onManage,
}) {
  return (
    <div
      className={`assistant-history-item${active ? ' assistant-history-item-active' : ''}`}
    >
      <button
        aria-current={active ? 'page' : undefined}
        className="assistant-history-select"
        onClick={() => onSelect(conversation.id)}
        type="button"
      >
        <MessageSquareText aria-hidden="true" size={15} />
        <span>
          <strong>{conversation.title}</strong>
          <small>{formatActivity(conversation.last_message_at || conversation.updated_at)}</small>
        </span>
      </button>
      <details className="assistant-history-menu">
        <summary aria-label={`Conversation actions for ${conversation.title}`}>
          <MoreHorizontal aria-hidden="true" size={17} />
        </summary>
        <div>
          <button onClick={() => onManage('rename', conversation)} type="button">
            <Pencil aria-hidden="true" size={14} /> Rename
          </button>
          <button onClick={() => onManage('delete', conversation)} type="button">
            <Trash2 aria-hidden="true" size={14} /> Delete
          </button>
        </div>
      </details>
    </div>
  )
}

export default function AssistantPage() {
  const { activeOrganization } = useWorkspace()
  const organizationId = activeOrganization?.id
  const { conversationId } = useParams()
  const navigate = useNavigate()
  const notify = useToast()
  const currentScope = scopeKey(organizationId, conversationId)
  const previousOrganizationId = useRef(organizationId)
  const scopeRef = useRef(currentScope)
  const organizationRef = useRef(organizationId)
  const listRequest = useRef(0)
  const detailRequest = useRef(0)
  const retryRequest = useRef(null)
  const pendingTurn = useRef(null)
  const messageScrollRef = useRef(null)
  const shouldAutoScroll = useRef(true)

  const [conversationData, setConversationData] = useState({
    organizationId: '',
    items: [],
    total: 0,
    page: 1,
  })
  const [listLoading, setListLoading] = useState(false)
  const [listError, setListError] = useState(null)
  const [messagesData, setMessagesData] = useState({
    scope: '',
    conversation: null,
    messages: [],
    total: 0,
  })
  const [loadingScope, setLoadingScope] = useState('')
  const [detailError, setDetailError] = useState(null)
  const [documents, setDocuments] = useState([])
  const [documentsLoading, setDocumentsLoading] = useState(false)
  const [documentsError, setDocumentsError] = useState(null)
  const [documentOrganizationId, setDocumentOrganizationId] = useState('')
  const [selectedDocumentIds, setSelectedDocumentIds] = useState([])
  const [draft, setDraft] = useState('')
  const [submittingScope, setSubmittingScope] = useState('')
  const [submitError, setSubmitError] = useState(null)
  const [sidebarOpen, setSidebarOpen] = useState(true)
  const [manageTarget, setManageTarget] = useState(null)
  const [manageMode, setManageMode] = useState('')
  const [manageTitle, setManageTitle] = useState('')
  const [manageLoading, setManageLoading] = useState(false)
  const [manageError, setManageError] = useState('')
  const [previewSource, setPreviewSource] = useState(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [copiedMessageId, setCopiedMessageId] = useState('')
  const submitting = submittingScope === currentScope

  useEffect(() => {
    scopeRef.current = currentScope
    organizationRef.current = organizationId
  }, [currentScope, organizationId])

  useEffect(() => {
    if (previousOrganizationId.current === organizationId) return
    previousOrganizationId.current = organizationId
    if (conversationId) navigate('/assistant', { replace: true })
  }, [conversationId, navigate, organizationId])

  const visibleConversations =
    conversationData.organizationId === organizationId
      ? conversationData.items
      : []
  const visibleMessages =
    messagesData.scope === currentScope ? messagesData.messages : []
  const visibleConversation =
    messagesData.scope === currentScope
      ? messagesData.conversation
      : visibleConversations.find((item) => item.id === conversationId)
  const conversationLoading = loadingScope === currentScope
  const visibleDocuments =
    documentOrganizationId === organizationId ? documents : []
  const selectedIds =
    documentOrganizationId === organizationId ? selectedDocumentIds : []
  const canLoadMore =
    conversationData.organizationId === organizationId &&
    visibleConversations.length < conversationData.total

  const loadConversationPage = useCallback(
    async (page = 1, append = false) => {
      if (!organizationId) return
      const request = ++listRequest.current
      setListLoading(true)
      setListError(null)
      try {
        const result = await listConversations(
          organizationId,
          page,
          PAGE_SIZE,
        )
        if (
          request !== listRequest.current ||
          organizationRef.current !== organizationId
        ) return
        setConversationData((current) => ({
          organizationId,
          items: append && current.organizationId === organizationId
            ? [...current.items, ...result.items]
            : result.items,
          total: result.total,
          page: result.page,
        }))
      } catch (error) {
        if (
          request === listRequest.current &&
          organizationRef.current === organizationId
        ) setListError(error)
      } finally {
        if (request === listRequest.current) setListLoading(false)
      }
    },
    [organizationId],
  )

  const loadConversationDetail = useCallback(
    async (targetConversationId, targetOrganizationId = organizationId) => {
      if (!targetOrganizationId || !targetConversationId) return
      const targetScope = scopeKey(targetOrganizationId, targetConversationId)
      const request = ++detailRequest.current
      setLoadingScope(targetScope)
      setDetailError(null)
      try {
        const result = await getConversation(
          targetOrganizationId,
          targetConversationId,
        )
        if (
          request !== detailRequest.current ||
          scopeRef.current !== targetScope
        ) return
        let displayedMessages = result.messages
        const pending = pendingTurn.current
        if (pending?.scope === targetScope) {
          const lastUser = [...result.messages]
            .reverse()
            .find((message) => message.role === 'USER')
          const lastMessage = result.messages.at(-1)
          const pendingTime = Date.parse(pending.user.created_at)
          const lastUserTime = Date.parse(lastUser?.created_at || '')
          const lastMessageTime = Date.parse(lastMessage?.created_at || '')
          const hasPendingUser =
            lastUser?.content === pending.user.content &&
            Number.isFinite(lastUserTime) &&
            lastUserTime >= pendingTime - 30000
          const hasPendingAssistant =
            lastMessage?.role === 'ASSISTANT' &&
            Number.isFinite(lastMessageTime) &&
            lastMessageTime >= pendingTime - 30000
          if (hasPendingUser && hasPendingAssistant) {
            pendingTurn.current = null
          } else {
            displayedMessages = [
              ...result.messages,
              ...(hasPendingUser ? [] : [pending.user]),
              ...(hasPendingAssistant ? [] : [pending.assistant]),
            ].sort(
              (left, right) =>
                Date.parse(left.created_at) - Date.parse(right.created_at),
            )
          }
        }
        setMessagesData({
          scope: targetScope,
          conversation: result,
          messages: displayedMessages,
          total: result.total_messages,
        })
      } catch (error) {
        if (
          request === detailRequest.current &&
          scopeRef.current === targetScope
        ) setDetailError(error)
      } finally {
        if (
          request === detailRequest.current &&
          scopeRef.current === targetScope
        ) setLoadingScope('')
      }
    },
    [organizationId],
  )

  useEffect(() => {
    if (!organizationId) {
      setConversationData({ organizationId: '', items: [], total: 0, page: 1 })
      setListLoading(false)
      return undefined
    }
    listRequest.current += 1
    setConversationData((current) =>
      current.organizationId === organizationId
        ? current
        : { organizationId, items: [], total: 0, page: 1 },
    )
    void loadConversationPage(1, false)
    return () => {
      listRequest.current += 1
    }
  }, [loadConversationPage, organizationId])

  useEffect(() => {
    if (!organizationId) return undefined
    const requestOrganizationId = organizationId
    let active = true
    setDocumentsLoading(true)
    setDocumentsError(null)
    setDocuments([])
    setDocumentOrganizationId('')
    setSelectedDocumentIds([])
    listAllActiveDocuments(requestOrganizationId)
      .then((result) => {
        if (!active || organizationRef.current !== requestOrganizationId) return
        setDocuments(result)
        setDocumentOrganizationId(requestOrganizationId)
      })
      .catch(() => {
        if (active && organizationRef.current === requestOrganizationId) {
          setDocuments([])
          setDocumentsError(
            new Error('Authorized documents could not be loaded.'),
          )
          setDocumentOrganizationId(requestOrganizationId)
        }
      })
      .finally(() => {
        if (active && organizationRef.current === requestOrganizationId) {
          setDocumentsLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [organizationId])

  useEffect(() => {
    const pending = pendingTurn.current
    setMessagesData({
      scope: currentScope,
      conversation: null,
      messages: pending?.scope === currentScope
        ? [pending.user, pending.assistant]
        : [],
      total: 0,
    })
    setDraft('')
    setSubmitError(null)
    const retry = retryRequest.current
    if (
      retry &&
      (retry.organizationId !== organizationId ||
        retry.conversationId !== conversationId)
    ) retryRequest.current = null
    setPreviewSource(null)
    setPreviewLoading(false)
    setDetailError(null)
    setManageTarget(null)
    shouldAutoScroll.current = true
    if (!organizationId || !conversationId) {
      detailRequest.current += 1
      setMessagesData({
        scope: currentScope,
        conversation: null,
        messages: [],
        total: 0,
      })
      setLoadingScope('')
      return undefined
    }
    void loadConversationDetail(conversationId, organizationId)
    return () => {
      detailRequest.current += 1
    }
  }, [conversationId, currentScope, loadConversationDetail, organizationId])

  useEffect(() => {
    if (!shouldAutoScroll.current || !messageScrollRef.current) return
    messageScrollRef.current.scrollTop = messageScrollRef.current.scrollHeight
  }, [visibleMessages.length, submitting, currentScope])

  async function handleNewConversation() {
    if (!organizationId || submitting) return
    setManageError('')
    try {
      const created = await createConversation(organizationId)
      if (organizationRef.current !== organizationId) return
      setConversationData((current) => ({
        organizationId,
        items: [
          created,
          ...(current.organizationId === organizationId ? current.items : []),
        ],
        total: current.organizationId === organizationId
          ? current.total + 1
          : 1,
        page: current.organizationId === organizationId ? current.page : 1,
      }))
      navigate(`/assistant/${created.id}`)
    } catch (error) {
      notify(friendlyError(error), 'error')
    }
  }

  function openManage(mode, conversation) {
    setManageMode(mode)
    setManageTarget(conversation)
    setManageTitle(conversation.title)
    setManageError('')
  }

  async function confirmManage(event) {
    event.preventDefault()
    if (!organizationId || !manageTarget) return
    setManageLoading(true)
    setManageError('')
    try {
      if (manageMode === 'rename') {
        const saved = await renameConversation(
          organizationId,
          manageTarget.id,
          manageTitle.trim(),
        )
        if (organizationRef.current !== organizationId) return
        setConversationData((current) => ({
          ...current,
          items: current.items.map((item) =>
            item.id === saved.id ? saved : item,
          ),
        }))
        setMessagesData((current) =>
          current.scope === scopeKey(organizationId, saved.id)
            ? { ...current, conversation: saved }
            : current,
        )
        notify('Conversation renamed.')
      } else {
        await deleteConversation(organizationId, manageTarget.id)
        if (organizationRef.current !== organizationId) return
        setConversationData((current) => ({
          ...current,
          items: current.items.filter((item) => item.id !== manageTarget.id),
          total: Math.max(0, current.total - 1),
        }))
        if (conversationId === manageTarget.id) {
          setMessagesData({
            scope: scopeKey(organizationId, null),
            conversation: null,
            messages: [],
            total: 0,
          })
          navigate('/assistant', { replace: true })
        }
        notify('Conversation deleted.')
      }
      setManageTarget(null)
    } catch (error) {
      setManageError(friendlyError(error))
    } finally {
      setManageLoading(false)
    }
  }

  async function handleOpenCitation(messageId, citation) {
    if (!organizationId || !conversationId) return
    const targetScope = scopeKey(organizationId, conversationId)
    setPreviewLoading(true)
    try {
      const result = await getMessageCitations(
        organizationId,
        conversationId,
        messageId,
      )
      if (scopeRef.current !== targetScope) return
      const authorizedSource = result.items.find(
        (item) => item.source_id === citation.source_id,
      )
      if (!authorizedSource) {
        throw new Error('This citation is no longer accessible.')
      }
      setPreviewSource({
        ...authorizedSource,
        previewScope: targetScope,
      })
    } catch (error) {
      if (scopeRef.current === targetScope) notify(friendlyError(error), 'error')
    } finally {
      if (scopeRef.current === targetScope) setPreviewLoading(false)
    }
  }

  async function copyAnswer(content, messageId) {
    try {
      await navigator.clipboard.writeText(content)
      setCopiedMessageId(messageId)
      window.setTimeout(() => setCopiedMessageId(''), 1500)
    } catch {
      notify('Copy is unavailable in this browser.', 'error')
    }
  }

  async function submitMessage(event) {
    event?.preventDefault()
    const content = draft.trim()
    if (
      !organizationId ||
      !content ||
      content.length > MAX_MESSAGE_CHARACTERS ||
      submitting ||
      (conversationId && (conversationLoading || detailError))
    ) return

    const targetOrganizationId = organizationId
    let targetConversationId = conversationId
    let targetScope = currentScope
    const initialScope = currentScope
    const documentIds = [...selectedIds]
    setSubmitError(null)
    setSubmittingScope(initialScope)
    shouldAutoScroll.current = true
    try {
      if (!targetConversationId) {
        const created = await createConversation(targetOrganizationId)
        if (organizationRef.current !== targetOrganizationId) return
        targetConversationId = created.id
        setConversationData((current) => ({
          organizationId: targetOrganizationId,
          items: [
            created,
            ...(current.organizationId === targetOrganizationId
              ? current.items
              : []),
          ],
          total: current.organizationId === targetOrganizationId
            ? current.total + 1
            : 1,
          page: current.organizationId === targetOrganizationId
            ? current.page
            : 1,
        }))
        if (scopeRef.current !== initialScope) return
        navigate(`/assistant/${targetConversationId}`)
        targetScope = scopeKey(
          targetOrganizationId,
          targetConversationId,
        )
        setSubmittingScope(targetScope)
      }

      targetScope = scopeKey(targetOrganizationId, targetConversationId)
      const previousRetry = retryRequest.current
      const isRetry = Boolean(
        previousRetry &&
        previousRetry.organizationId === targetOrganizationId &&
        previousRetry.conversationId === targetConversationId &&
        previousRetry.content === content &&
        JSON.stringify(previousRetry.documentIds) === JSON.stringify(documentIds),
      )
      const requestId = isRetry
        ? previousRetry.requestId
        : crypto.randomUUID()
      retryRequest.current = {
        organizationId: targetOrganizationId,
        conversationId: targetConversationId,
        content,
        documentIds,
        requestId,
      }

      const localUserId = `local-user-${requestId}`
      const localAssistantId = `local-assistant-${requestId}`
      const optimisticUser = {
        id: localUserId,
        role: 'USER',
        content,
        status: 'COMPLETED',
        created_at: new Date().toISOString(),
      }
      const optimisticAssistant = {
        id: localAssistantId,
        role: 'ASSISTANT',
        content: '',
        status: 'PROCESSING',
        created_at: new Date().toISOString(),
        citations: [],
      }
      if (!isRetry) {
        pendingTurn.current = {
          scope: targetScope,
          user: optimisticUser,
          assistant: optimisticAssistant,
        }
      }
      if (
        !isRetry &&
        (scopeRef.current === targetScope ||
          (!conversationId && scopeRef.current === initialScope))
      ) {
        setMessagesData((current) => ({
          scope: targetScope,
          conversation: current.scope === targetScope
            ? current.conversation
            : null,
          total: current.scope === targetScope ? current.total : 0,
          messages: [
            ...(current.scope === targetScope
              ? current.messages.filter(
                  (message) =>
                    message.id !== localUserId &&
                    message.id !== localAssistantId,
                )
              : []),
            optimisticUser,
            optimisticAssistant,
          ],
        }))
      }

      const response = await sendConversationMessage(
        targetOrganizationId,
        targetConversationId,
        {
          content,
          request_id: requestId,
          document_ids: documentIds.length ? documentIds : null,
        },
      )
      if (organizationRef.current !== targetOrganizationId) return
      if (pendingTurn.current?.scope === targetScope) {
        pendingTurn.current = null
      }
      if (scopeRef.current === targetScope) {
        const completedAt = new Date().toISOString()
        setMessagesData((current) => ({
          ...current,
          messages: current.scope === targetScope
            ? current.messages.map((message) => {
                if (message.id === localUserId) {
                  return { ...message, id: response.user_message_id }
                }
                if (message.id === localAssistantId) {
                  return {
                    ...message,
                    id: response.assistant_message_id,
                    content: response.answer,
                    status: response.status,
                    answer_status: response.answer_status,
                    completed_at: completedAt,
                    citations: response.citations,
                    content_suppressed: response.content_suppressed,
                  }
                }
                return message
              })
            : current.messages,
        }))
      }
      if (scopeRef.current === targetScope) {
        setDraft('')
        setSubmitError(null)
        retryRequest.current = null
      }
      if (
        response.status === 'COMPLETED' &&
        scopeRef.current === targetScope
      ) {
        await loadConversationDetail(
          targetConversationId,
          targetOrganizationId,
        )
      } else if (response.status === 'FAILED') {
        if (scopeRef.current === targetScope) {
          setSubmitError(
            new Error(
              response.error_code === 'GENERATION_DISABLED'
                ? 'Answer generation is disabled by the administrator.'
                : 'The answer could not be generated. You can try a new message.',
            ),
          )
        }
        if (scopeRef.current === targetScope) {
          await loadConversationDetail(
            targetConversationId,
            targetOrganizationId,
          )
        }
      }
      void loadConversationPage(1, false)
    } catch (error) {
      if (organizationRef.current !== targetOrganizationId) return
      if (scopeRef.current === targetScope || scopeRef.current === initialScope) {
        setSubmitError(error)
        setDraft(content)
      }
      if (error instanceof ApiError) {
        retryRequest.current = null
        if (pendingTurn.current?.scope === targetScope) {
          pendingTurn.current = null
        }
      }
      if (
        targetConversationId &&
        scopeRef.current === targetScope
      ) {
        await loadConversationDetail(
          targetConversationId,
          targetOrganizationId,
        )
      }
    } finally {
      setSubmittingScope((current) =>
        current === targetScope || current === initialScope ? '' : current,
      )
    }
  }

  const conversationTitle =
    visibleConversation?.title || (conversationId ? 'Conversation' : 'New chat')
  const statusMessage = submitError ? friendlyError(submitError) : ''
  const canSubmit =
    Boolean(organizationId) &&
    Boolean(draft.trim()) &&
    draft.length <= MAX_MESSAGE_CHARACTERS &&
    !submitting &&
    (!conversationId || (!conversationLoading && !detailError))

  return (
    <div className={`assistant-workspace${sidebarOpen ? '' : ' assistant-workspace-sidebar-closed'}`}>
      <aside
        aria-label="Your conversation history"
        className="assistant-history"
        hidden={!sidebarOpen}
      >
        <div className="assistant-history-header">
          <div>
            <span className="eyebrow">Private workspace</span>
            <h2>Assistant</h2>
          </div>
          <button
            aria-label="Close conversation history"
            className="icon-button assistant-history-close"
            onClick={() => setSidebarOpen(false)}
            type="button"
          >
            <X aria-hidden="true" size={17} />
          </button>
        </div>
        <Button
          className="assistant-new-chat"
          disabled={!organizationId || submitting}
          onClick={() => void handleNewConversation()}
        >
          <Plus aria-hidden="true" size={16} />
          New chat
        </Button>
        <div className="assistant-history-label">Your conversations</div>
        <div className="assistant-history-list">
          {listLoading && !visibleConversations.length ? (
            <div className="assistant-history-skeletons">
              {[1, 2, 3].map((item) => (
                <Skeleton height="54px" key={item} />
              ))}
            </div>
          ) : listError ? (
            <div className="assistant-history-error">
              <span>{friendlyError(listError)}</span>
              <Button
                onClick={() => void loadConversationPage(1, false)}
                size="small"
                variant="secondary"
              >
                Retry
              </Button>
            </div>
          ) : visibleConversations.length ? (
            visibleConversations.map((conversation) => (
              <ConversationListItem
                active={conversation.id === conversationId}
                conversation={conversation}
                key={conversation.id}
                onManage={openManage}
                onSelect={(id) => navigate(`/assistant/${id}`)}
              />
            ))
          ) : (
            <p className="assistant-history-empty">Your chats will appear here.</p>
          )}
          {canLoadMore ? (
            <Button
              className="assistant-load-more"
              disabled={listLoading}
              loading={listLoading}
              onClick={() => void loadConversationPage(conversationData.page + 1, true)}
              size="small"
              variant="ghost"
            >
              Load more
            </Button>
          ) : null}
        </div>
        <div className="assistant-history-footer">
          <ShieldCheck aria-hidden="true" size={15} />
          <span>Only you can access these conversations.</span>
        </div>
      </aside>

      <section className="assistant-main">
        <header className="assistant-topbar">
          <div className="assistant-topbar-title">
            {!sidebarOpen ? (
              <button
                aria-label="Open conversation history"
                className="icon-button"
                onClick={() => setSidebarOpen(true)}
                type="button"
              >
                <ChevronRight aria-hidden="true" size={18} />
              </button>
            ) : null}
            <div>
              <span className="eyebrow">{activeOrganization?.name || 'Organization'}</span>
              <h2>{conversationTitle}</h2>
            </div>
          </div>
          <div className="assistant-topbar-actions">
            {conversationId && visibleConversation ? (
              <button
                aria-label="Rename conversation"
                className="icon-button"
                onClick={() => openManage('rename', visibleConversation)}
                title="Rename conversation"
                type="button"
              >
                <Pencil aria-hidden="true" size={16} />
              </button>
            ) : null}
            <Badge variant="neutral">Private to you</Badge>
          </div>
        </header>

        <div
          className="assistant-message-scroll"
          onScroll={(event) => {
            const element = event.currentTarget
            shouldAutoScroll.current =
              element.scrollHeight - element.scrollTop - element.clientHeight < 72
          }}
          ref={messageScrollRef}
        >
          {conversationLoading ? (
            <div aria-label="Loading conversation" className="assistant-loading-thread">
              <Skeleton height="76px" />
              <Skeleton height="130px" />
              <Skeleton height="88px" />
            </div>
          ) : detailError ? (
            <ErrorState
              message={friendlyError(detailError)}
              onRetry={() => void loadConversationDetail(conversationId)}
              title="Conversation unavailable"
            />
          ) : !conversationId || !visibleMessages.length ? (
            <div className="assistant-welcome">
              <span className="assistant-welcome-icon"><Sparkles size={22} /></span>
              <span className="eyebrow">Grounded answers from your knowledge</span>
              <h3>What would you like to know?</h3>
              <p>
                Ask a question about documents you are authorized to access.
                Answers include sources so you can verify the details.
              </p>
              <div className="assistant-starters">
                {[
                  'Summarize the key points in the latest policy.',
                  'What requirements apply to this process?',
                  'Compare the guidance across relevant documents.',
                ].map((question) => (
                  <button
                    key={question}
                    onClick={() => setDraft(question)}
                    type="button"
                  >
                    <span>{question}</span>
                    <ChevronRight aria-hidden="true" size={15} />
                  </button>
                ))}
              </div>
              <p className="assistant-verification-note">
                AI-generated answers can be incomplete. Verify important
                information against the cited source documents.
              </p>
            </div>
          ) : (
            <div className="assistant-thread">
              {visibleMessages.map((message) => (
                <Message
                  key={message.id}
                  message={message}
                  onCopy={(content) => void copyAnswer(content, message.id)}
                  onOpenCitation={(messageId, citation) =>
                    void handleOpenCitation(messageId, citation)
                  }
                />
              ))}
              {previewLoading ? (
                <p className="assistant-source-revalidating" role="status">
                  Rechecking source access…
                </p>
              ) : null}
            </div>
          )}
        </div>

        <div className="assistant-composer-area">
          {submitError ? (
            <div className="assistant-submit-error" role="alert">
              <span>{statusMessage}</span>
              {draft.trim() && !submitting ? (
                <button
                  className="assistant-retry-button"
                  onClick={() => void submitMessage()}
                  type="button"
                >
                  Retry
                </button>
              ) : null}
              <button
                aria-label="Dismiss message error"
                onClick={() => setSubmitError(null)}
                type="button"
              >
                <X aria-hidden="true" size={15} />
              </button>
            </div>
          ) : null}
          <form
            className="assistant-composer"
            onSubmit={(event) => void submitMessage(event)}
          >
            <DocumentScope
              documents={visibleDocuments}
              error={documentOrganizationId === organizationId ? documentsError : null}
              loading={documentsLoading && documentOrganizationId !== organizationId}
              onChange={setSelectedDocumentIds}
              selectedIds={selectedIds}
            />
            <label className="sr-only" htmlFor="assistant-message-input">
              Ask a question
            </label>
            <textarea
              aria-describedby="assistant-composer-help"
              id="assistant-message-input"
              maxLength={MAX_MESSAGE_CHARACTERS}
              onChange={(event) => {
                setDraft(event.target.value)
                setSubmitError(null)
              }}
              onKeyDown={(event) => {
                if (
                  event.key === 'Enter' &&
                  !event.shiftKey &&
                  !event.nativeEvent.isComposing
                ) {
                  event.preventDefault()
                  void submitMessage()
                }
              }}
              placeholder="Ask a question about your organization’s documents…"
              rows={3}
              value={draft}
            />
            <div className="assistant-composer-footer">
              <span id="assistant-composer-help">
                Enter to send · Shift+Enter for a new line · {draft.length}/{MAX_MESSAGE_CHARACTERS.toLocaleString()}
              </span>
              <Button
                disabled={!canSubmit}
                loading={submitting}
                type="submit"
              >
                {submitting ? 'Working' : 'Send'}
                {!submitting ? <Send aria-hidden="true" size={15} /> : null}
              </Button>
            </div>
          </form>
          <p className="assistant-composer-disclaimer">
            Answers use authorized documents and may be incomplete. Please
            verify important information in the cited sources.
          </p>
        </div>
      </section>

      <Modal
        description={
          manageMode === 'rename'
            ? 'Choose a clear name for this private conversation.'
            : 'This permanently deletes the conversation and its messages.'
        }
        onClose={() => {
          if (!manageLoading) setManageTarget(null)
        }}
        open={Boolean(manageTarget)}
        title={manageMode === 'rename' ? 'Rename conversation' : 'Delete conversation'}
      >
        {manageMode === 'rename' ? (
          <form className="modal-form" onSubmit={(event) => void confirmManage(event)}>
            <Input
              autoFocus
              label="Conversation title"
              maxLength={160}
              onChange={(event) => setManageTitle(event.target.value)}
              value={manageTitle}
            />
            {manageError ? <p className="field-message field-message-error">{manageError}</p> : null}
            <div className="modal-form-actions">
              <Button
                disabled={manageLoading}
                onClick={() => setManageTarget(null)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                disabled={!manageTitle.trim() || manageTitle.length > 160}
                loading={manageLoading}
                type="submit"
              >
                Save title
              </Button>
            </div>
          </form>
        ) : (
          <div className="assistant-delete-confirm">
            <p>
              Delete <strong>{manageTarget?.title}</strong>? This action cannot
              be undone.
            </p>
            {manageError ? <p className="field-message field-message-error">{manageError}</p> : null}
            <div className="modal-form-actions">
              <Button
                disabled={manageLoading}
                onClick={() => setManageTarget(null)}
                variant="secondary"
              >
                Cancel
              </Button>
              <Button
                loading={manageLoading}
                onClick={(event) => void confirmManage(event)}
                variant="danger"
              >
                Delete conversation
              </Button>
            </div>
          </div>
        )}
      </Modal>

      <DocumentSourcePreview
        onClose={() => setPreviewSource(null)}
        organizationId={organizationId}
        source={previewSource?.previewScope === currentScope ? previewSource : null}
      />
      <span aria-live="polite" className="sr-only">
        {copiedMessageId ? 'Answer copied to clipboard.' : ''}
      </span>
    </div>
  )
}
