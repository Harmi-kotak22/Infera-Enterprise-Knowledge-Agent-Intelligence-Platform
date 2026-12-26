import { apiRequest } from './client'

const conversationPath = (organizationId) =>
  `/organizations/${organizationId}/conversations`

export function listConversations(organizationId, page = 1, pageSize = 20) {
  const query = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  })
  return apiRequest(`${conversationPath(organizationId)}?${query}`)
}

export function createConversation(organizationId, title = 'New conversation') {
  return apiRequest(conversationPath(organizationId), {
    method: 'POST',
    body: JSON.stringify({ title }),
  })
}

export async function getConversation(organizationId, conversationId) {
  const path = `${conversationPath(organizationId)}/${conversationId}`
  const pageSize = 50
  const firstPage = await apiRequest(
    `${path}?page=1&page_size=${pageSize}`,
  )
  const pageCount = Math.ceil(firstPage.total_messages / pageSize)
  if (pageCount <= 1) return firstPage

  const remaining = await Promise.all(
    Array.from({ length: pageCount - 1 }, (_, index) =>
      apiRequest(`${path}?page=${index + 2}&page_size=${pageSize}`),
    ),
  )
  return {
    ...firstPage,
    messages: [
      ...firstPage.messages,
      ...remaining.flatMap((page) => page.messages),
    ],
  }
}

export function renameConversation(organizationId, conversationId, title) {
  return apiRequest(
    `${conversationPath(organizationId)}/${conversationId}`,
    {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    },
  )
}

export function deleteConversation(organizationId, conversationId) {
  return apiRequest(
    `${conversationPath(organizationId)}/${conversationId}`,
    { method: 'DELETE' },
  )
}

export function sendConversationMessage(
  organizationId,
  conversationId,
  payload,
) {
  return apiRequest(
    `${conversationPath(organizationId)}/${conversationId}/messages`,
    {
      method: 'POST',
      body: JSON.stringify(payload),
    },
  )
}

export function getMessageCitations(
  organizationId,
  conversationId,
  messageId,
) {
  return apiRequest(
    `${conversationPath(organizationId)}/${conversationId}/messages/${messageId}/citations`,
  )
}
