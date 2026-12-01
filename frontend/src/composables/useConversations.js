import { computed, ref, watch } from 'vue'

const STORAGE_KEY = 'hermes-chat-conversations-v1'
const ACTIVE_KEY = 'hermes-chat-active-conversation-v1'

export function createId() {
  return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function normalizeMessage(message, recoverInterrupted = false) {
  if (!message || !['user', 'assistant'].includes(message.role)) return null
  const status = ['completed', 'error', 'loading', 'streaming'].includes(message.status)
    ? message.status
    : 'completed'
  const wasInterrupted = recoverInterrupted && ['loading', 'streaming'].includes(status)
  return {
    id: typeof message.id === 'string' ? message.id : createId(),
    role: message.role,
    content: typeof message.content === 'string' ? message.content : '',
    status: wasInterrupted ? 'error' : status,
    error:
      wasInterrupted
        ? 'This response was interrupted. Retry to continue.'
        : typeof message.error === 'string'
          ? message.error
          : null,
    inputMode: message.inputMode === 'voice' ? 'voice' : 'text',
    provider:
      typeof message.provider === 'string' && message.provider.trim()
        ? message.provider.trim().slice(0, 100)
        : null,
    model:
      typeof message.model === 'string' && message.model.trim()
        ? message.model.trim().slice(0, 200)
        : null,
    modelLabel:
      typeof message.modelLabel === 'string' && message.modelLabel.trim()
        ? message.modelLabel.trim().slice(0, 320)
        : null,
    progress: !recoverInterrupted && typeof message.progress === 'string' ? message.progress : null,
    activities:
      !recoverInterrupted && Array.isArray(message.activities)
        ? message.activities.slice(-6).map((activity) => ({
            id: String(activity?.id || createId()),
            label: String(activity?.label || 'Working...').slice(0, 300),
            status: activity?.status === 'completed' ? 'completed' : 'running',
          }))
        : [],
    approval:
      !recoverInterrupted && message.approval && typeof message.approval === 'object'
        ? { ...message.approval }
        : null,
    createdAt: Number(message.createdAt) || Date.now(),
  }
}

function loadConversations() {
  try {
    const parsed = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]')
    if (!Array.isArray(parsed)) return []
    return parsed
      .filter((item) => item && typeof item.id === 'string')
      .map((item) => ({
        id: item.id,
        title: typeof item.title === 'string' && item.title.trim() ? item.title : 'New chat',
        messages: Array.isArray(item.messages)
          ? item.messages.map((message) => normalizeMessage(message, true)).filter(Boolean)
          : [],
        createdAt: Number(item.createdAt) || Date.now(),
        updatedAt: Number(item.updatedAt) || Date.now(),
      }))
      .slice(0, 100)
  } catch {
    return []
  }
}

export function useConversations() {
  const conversations = ref(loadConversations())
  const savedActiveId = localStorage.getItem(ACTIVE_KEY)
  const activeConversationId = ref(
    conversations.value.some((item) => item.id === savedActiveId) ? savedActiveId : null,
  )
  const storageError = ref('')

  const activeConversation = computed(
    () => conversations.value.find((item) => item.id === activeConversationId.value) || null,
  )

  function persist() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(conversations.value))
      if (activeConversationId.value) {
        localStorage.setItem(ACTIVE_KEY, activeConversationId.value)
      } else {
        localStorage.removeItem(ACTIVE_KEY)
      }
      storageError.value = ''
    } catch {
      storageError.value = 'Conversation history could not be saved. Browser storage may be full.'
    }
  }

  watch([conversations, activeConversationId], persist, { deep: true })

  function getConversation(id) {
    return conversations.value.find((item) => item.id === id) || null
  }

  function createConversation() {
    const now = Date.now()
    const conversation = {
      id: createId(),
      title: 'New chat',
      messages: [],
      createdAt: now,
      updatedAt: now,
    }
    conversations.value.unshift(conversation)
    activeConversationId.value = conversation.id
    return conversation
  }

  function startNewConversation() {
    if (activeConversation.value && activeConversation.value.messages.length === 0) {
      return activeConversation.value
    }
    return createConversation()
  }

  function selectConversation(id) {
    if (getConversation(id)) activeConversationId.value = id
  }

  function removeConversation(id) {
    const index = conversations.value.findIndex((item) => item.id === id)
    if (index === -1) return
    conversations.value.splice(index, 1)
    if (activeConversationId.value === id) {
      activeConversationId.value = conversations.value[0]?.id || null
    }
  }

  function touchConversation(id) {
    const index = conversations.value.findIndex((item) => item.id === id)
    if (index === -1) return
    conversations.value[index].updatedAt = Date.now()
    if (index > 0) {
      const [conversation] = conversations.value.splice(index, 1)
      conversations.value.unshift(conversation)
    }
  }

  function addMessage(conversationId, message) {
    const conversation = getConversation(conversationId)
    if (!conversation) return null
    const normalized = normalizeMessage({
      ...message,
      id: message.id || createId(),
      createdAt: message.createdAt || Date.now(),
    })
    conversation.messages.push(normalized)
    touchConversation(conversationId)
    return normalized
  }

  function updateMessage(conversationId, messageId, patch) {
    const conversation = getConversation(conversationId)
    const message = conversation?.messages.find((item) => item.id === messageId)
    if (!message) return
    Object.assign(message, patch)
    touchConversation(conversationId)
  }

  function titleFromMessage(conversationId, text) {
    const conversation = getConversation(conversationId)
    if (!conversation || conversation.title !== 'New chat') return
    const compact = text.replace(/\s+/g, ' ').trim()
    conversation.title = compact.length > 42 ? `${compact.slice(0, 42).trim()}…` : compact
  }

  return {
    conversations,
    activeConversationId,
    activeConversation,
    storageError,
    getConversation,
    createConversation,
    startNewConversation,
    selectConversation,
    removeConversation,
    addMessage,
    updateMessage,
    titleFromMessage,
  }
}
