<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { AlertCircle, Info, LoaderCircle, X } from '@lucide/vue'
import { createId, useConversations } from './composables/useConversations'
import { useIotDevice } from './composables/useIotDevice'
import { usePageNavigation } from './composables/usePageNavigation'
import { useSpeechRecognition } from './composables/useSpeechRecognition'
import { useSpeechSynthesis } from './composables/useSpeechSynthesis'
import { useTheme } from './composables/useTheme'
import { iotReading, statusSurface } from './utils/monitoringStatus'
import { confirmAction } from './utils/sweetAlert'
import BackupDownloadsPage from './pages/BackupDownloadsPage.vue'
import ChatPage from './pages/ChatPage.vue'
import DevicesPage from './pages/DevicesPage.vue'
import LoginPage from './pages/LoginPage.vue'
import NetworkMonitoringPage from './pages/NetworkMonitoringPage.vue'
import SecurityPage from './pages/SecurityPage.vue'
import UserManagementPage from './pages/UserManagementPage.vue'
import VoiceCallPage from './pages/VoiceCallPage.vue'
import VpsMonitoringPage from './pages/VpsMonitoringPage.vue'
import {
  getCurrentUser,
  getHermesModels,
  getPublicConfig,
  login as loginRequest,
  logout as logoutRequest,
  sendChatStream,
  submitChatApproval,
} from './services/api'

const {
  conversations,
  activeConversation,
  activeConversationId,
  storageError,
  getConversation,
  startNewConversation,
  selectConversation,
  removeConversation,
  addMessage,
  updateMessage,
  titleFromMessage,
} = useConversations()
const { theme, toggleTheme } = useTheme()
const { currentPage, navigate } = usePageNavigation()
const {
  status: iotStatus,
  vpsMetrics,
  socketState: iotSocketState,
  lastError: iotError,
  resetPending: iotResetPending,
  deviceOnline: iotDeviceOnline,
  refreshStatus: refreshIotStatus,
  refreshVpsMetrics,
  resetDemo: resetIotDemo,
  clearError: clearIotError,
  start: startIot,
  stop: stopIot,
} = useIotDevice({ autoStart: false })

const appName = ref('IMAJIN')
const maxMessageLength = ref(65_536)
const authState = ref('checking')
const currentUser = ref(null)
const authError = ref('')
const loginPending = ref(false)
const callActive = ref(false)
const callMuted = ref(false)
const callError = ref('')
const voiceLastResponse = ref('')
const mobileSidebarOpen = ref(false)
const sidebarCollapsed = ref(localStorage.getItem('hermes-chat-sidebar-collapsed') === 'true')
const modelCatalog = ref(null)
const modelSelection = ref({ provider: null, model: null })
const modelCatalogLoading = ref(false)
const modelCatalogError = ref('')
const pendingConversationIds = reactive(new Set())
const controllers = new Map()
const processedVoiceSessions = new Set()
const toast = ref(null)
let toastTimer
let relistenTimer
let modelCatalogRequest = 0
let voiceStartRequest = 0

const MODEL_SELECTION_STORAGE_PREFIX = 'vistra-hermes-model-selection-v1'

const currentTitle = computed(() => activeConversation.value?.title || 'New chat')
const activeIsLoading = computed(
  () => activeConversationId.value && pendingConversationIds.has(activeConversationId.value),
)
const lastAssistantEntry = computed(() => {
  const messages = activeConversation.value?.messages || []
  return [...messages].reverse().find((message) => message.role === 'assistant') || null
})
const lastAssistantMessage = computed(() =>
  lastAssistantEntry.value?.status === 'completed' ? lastAssistantEntry.value.content : '',
)
const voiceIsProcessing = computed(() => Boolean(activeIsLoading.value))
const replayableVoiceResponse = computed(
  () => voiceLastResponse.value || lastAssistantMessage.value,
)
const isAdmin = computed(() => currentUser.value?.role === 'admin')
function modelLabel(provider, model) {
  const name = modelCatalog.value?.providers?.find((item) => item.id === provider)?.name
  return `${name || provider || 'Hermes'} · ${model}`
}

const selectedModelLabel = computed(() => {
  const { provider, model } = modelSelection.value
  if (provider && model) return modelLabel(provider, model)
  const catalog = modelCatalog.value
  if (catalog?.default_provider) {
    return catalog.default_model
      ? `Default · ${modelLabel(catalog.default_provider, catalog.default_model)}`
      : 'No free model available'
  }
  return catalog?.active_model ? `Default · ${modelLabel(catalog.active_provider, catalog.active_model)}` : 'Hermes default'
})

const {
  isSupported: ttsSupported,
  isSpeaking,
  speechError: ttsSpeechError,
  speak: speakResponse,
  stopSpeaking,
  clearSpeechError: clearTtsError,
} = useSpeechSynthesis({ language: 'id-ID' })

const {
  isSupported: voiceRecognitionSupported,
  isListening,
  transcript: voiceTranscript,
  speechError: recognitionSpeechError,
  microphonePermission,
  microphonePermissionPending,
  requestMicrophonePermission,
  startListening,
  abortListening,
  clearTranscript,
  clearSpeechError,
} = useSpeechRecognition({
  language: 'id-ID',
  onFinal: handleVoiceTranscript,
})

const voiceError = computed(() => recognitionSpeechError.value || callError.value)

function showToast(message, { duration = 5000, tone = 'neutral' } = {}) {
  toast.value = { message, tone }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => {
    toast.value = null
  }, duration)
}

function modelStorageKey() {
  const identity = currentUser.value?.id || currentUser.value?.username
  return identity ? `${MODEL_SELECTION_STORAGE_PREFIX}:${identity}` : null
}

function findModelSelection(selection, catalog = modelCatalog.value) {
  if (!selection?.provider || !selection?.model || !catalog?.providers) return null
  const provider = catalog.providers.find((item) => item.id === selection.provider)
  const model = provider?.models?.find((item) => item.id === selection.model)
  return provider && model ? { provider: provider.id, model: model.id } : null
}

function persistModelSelection() {
  const key = modelStorageKey()
  if (!key) return
  try {
    if (modelSelection.value.provider && modelSelection.value.model) {
      localStorage.setItem(key, JSON.stringify(modelSelection.value))
    } else {
      localStorage.removeItem(key)
    }
  } catch {
    showToast('The model selection could not be saved in this browser.')
  }
}

function selectHermesModel(selection, { persist = true, notify = true } = {}) {
  if (!selection?.provider && !selection?.model) {
    modelSelection.value = { provider: null, model: null }
  } else {
    const available = findModelSelection(selection)
    if (!available) {
      showToast('The selected Hermes model is no longer available.')
      return false
    }
    modelSelection.value = available
  }
  if (persist) persistModelSelection()
  if (notify) showToast(`Model selected: ${selectedModelLabel.value}`)
  return true
}

function restoreModelSelection() {
  const key = modelStorageKey()
  if (!key) return
  let saved = null
  try {
    saved = JSON.parse(localStorage.getItem(key) || 'null')
  } catch {
    saved = null
  }
  if (!saved) {
    modelSelection.value = { provider: null, model: null }
    return
  }
  const available = findModelSelection(saved)
  if (available) {
    modelSelection.value = available
    return
  }
  modelSelection.value = { provider: null, model: null }
  try {
    localStorage.removeItem(key)
  } catch {
    // The in-memory fallback is still safe when browser storage is unavailable.
  }
  showToast('The saved model is unavailable. Hermes default will be used.')
}

async function refreshHermesModels({ force = false } = {}) {
  if (!isAdmin.value) return
  const requestId = ++modelCatalogRequest
  const userKey = modelStorageKey()
  modelCatalogLoading.value = true
  modelCatalogError.value = ''
  try {
    const catalog = await getHermesModels({ refresh: force })
    if (requestId !== modelCatalogRequest || userKey !== modelStorageKey()) return
    modelCatalog.value = catalog
    restoreModelSelection()
  } catch (error) {
    if (requestId !== modelCatalogRequest) return
    modelCatalogError.value = error.message || 'Could not load Hermes models.'
    if (force) showToast(modelCatalogError.value)
  } finally {
    if (requestId === modelCatalogRequest) modelCatalogLoading.value = false
  }
}

function newChat() {
  if (!isAdmin.value) return
  startNewConversation()
  mobileSidebarOpen.value = false
  navigate('chat')
}

function selectChat(id) {
  if (!isAdmin.value) return
  selectConversation(id)
  mobileSidebarOpen.value = false
  navigate('chat')
}

async function deleteChat(id) {
  const conversation = getConversation(id)
  if (!conversation) return
  const confirmed = await confirmAction({
    title: 'Hapus percakapan?',
    text: `“${conversation.title}” akan dihapus permanen.`,
    confirmText: 'Hapus',
    danger: true,
  })
  if (!confirmed) return

  for (const [messageId, entry] of controllers) {
    if (entry.conversationId === id) {
      entry.controller.abort()
      controllers.delete(messageId)
    }
  }
  pendingConversationIds.delete(id)
  removeConversation(id)
}

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem('hermes-chat-sidebar-collapsed', String(sidebarCollapsed.value))
}

function clearRelistenTimer() {
  if (relistenTimer) window.clearTimeout(relistenTimer)
  relistenTimer = null
}

function openVoicePage() {
  if (!isAdmin.value) return
  mobileSidebarOpen.value = false
  navigate('voice')
}

function openDevicesPage() {
  endVoiceCall()
  mobileSidebarOpen.value = false
  navigate('iot')
}

function openVpsPage() {
  endVoiceCall()
  mobileSidebarOpen.value = false
  navigate('vps')
}

function openNetworkPage() {
  endVoiceCall()
  mobileSidebarOpen.value = false
  navigate('network')
}

function openUsersPage() {
  if (!isAdmin.value) return
  endVoiceCall()
  mobileSidebarOpen.value = false
  navigate('users')
}

function openSecurityPage(section = 'security-overview') {
  if (!isAdmin.value) return
  endVoiceCall()
  mobileSidebarOpen.value = false
  navigate(section)
}

function endVoiceCall() {
  voiceStartRequest += 1
  callActive.value = false
  callMuted.value = false
  callError.value = ''
  voiceLastResponse.value = ''
  clearTtsError()
  clearSpeechError()
  clearRelistenTimer()
  abortListening({ clear: true })
  stopSpeaking()
}

function openChatPage() {
  if (!isAdmin.value) {
    openDevicesPage()
    return
  }
  endVoiceCall()
  mobileSidebarOpen.value = false
  navigate('chat')
}

function abortPendingRequests() {
  for (const { controller } of controllers.values()) controller.abort()
  controllers.clear()
  pendingConversationIds.clear()
}

function enforcePageAccess() {
  if (authState.value === 'checking') return
  if (!currentUser.value) {
    if (currentPage.value !== 'login') navigate('login')
    return
  }
  if (currentUser.value.role === 'pegawai') {
    if (!['iot', 'network', 'vps'].includes(currentPage.value)) navigate('iot')
    return
  }
  if (![
    'chat',
    'voice',
    'iot',
    'network',
    'vps',
    'users',
    'backups',
    'security-overview',
    'security-threats',
    'security-incidents',
    'security-logs',
  ].includes(currentPage.value)) navigate('iot')
}

function clearAuthenticatedSession(message = '') {
  endVoiceCall()
  abortPendingRequests()
  stopIot()
  currentUser.value = null
  modelCatalogRequest += 1
  modelCatalog.value = null
  modelSelection.value = { provider: null, model: null }
  modelCatalogLoading.value = false
  modelCatalogError.value = ''
  authState.value = 'anonymous'
  mobileSidebarOpen.value = false
  if (message) authError.value = message
  navigate('login')
}

async function handleLogin(credentials) {
  if (loginPending.value) return
  loginPending.value = true
  authError.value = ''
  try {
    const user = await loginRequest(credentials)
    currentUser.value = user
    authState.value = 'authenticated'
    navigate('iot')
    startIot()
    refreshMonitoring().catch(() => {})
    if (user.role === 'admin') refreshHermesModels()
  } catch (error) {
    authError.value = error.message || 'Could not sign in.'
  } finally {
    loginPending.value = false
  }
}

async function handleLogout() {
  const confirmed = await confirmAction({
    title: 'Logout dari IMAJIN?',
    text: 'Sesi pada perangkat ini akan diakhiri dan Anda perlu login kembali.',
    confirmText: 'Logout',
    danger: true,
  })
  if (!confirmed) return

  try {
    await logoutRequest()
  } catch (error) {
    showToast(error.message || 'Logout request failed.')
  } finally {
    clearAuthenticatedSession('')
  }
}

function handleUnauthorized() {
  if (authState.value === 'authenticated') {
    clearAuthenticatedSession('Your session expired. Please sign in again.')
  }
}

function beginVoiceListening() {
  if (!callActive.value || currentPage.value !== 'voice') return false
  if (voiceIsProcessing.value) return false

  clearRelistenTimer()
  callMuted.value = false
  callError.value = ''
  clearSpeechError()
  stopSpeaking()
  return startListening()
}

async function startVoiceCall() {
  if (microphonePermissionPending.value || voiceIsProcessing.value) return
  const requestId = ++voiceStartRequest
  callError.value = ''
  clearTtsError()
  clearSpeechError()
  if (!voiceRecognitionSupported.value) {
    callError.value = 'Voice recognition is not supported in this browser. Use Chrome or Edge.'
    return
  }

  const permissionGranted = await requestMicrophonePermission()
  if (
    !permissionGranted ||
    requestId !== voiceStartRequest ||
    currentPage.value !== 'voice' || voiceIsProcessing.value
  ) {
    return
  }

  callActive.value = true
  callMuted.value = false
  voiceLastResponse.value = ''
  clearTranscript()
  beginVoiceListening()
}

function queueVoiceListening(delay = 350) {
  clearRelistenTimer()
  if (
    !callActive.value ||
    callMuted.value ||
    voiceIsProcessing.value ||
    voiceError.value ||
    currentPage.value !== 'voice'
  ) {
    return
  }

  relistenTimer = window.setTimeout(() => {
    relistenTimer = null
    if (!isListening.value && !isSpeaking.value && !voiceIsProcessing.value) {
      beginVoiceListening()
    }
  }, delay)
}

async function toggleCallMicrophone() {
  if (!callActive.value || voiceIsProcessing.value) return
  if (isListening.value) {
    callMuted.value = true
    abortListening()
    return
  }

  if (microphonePermission.value !== 'granted') {
    const permissionGranted = await requestMicrophonePermission()
    if (!permissionGranted || !callActive.value) return
  }
  callMuted.value = false
  beginVoiceListening()
}

function stopCallSpeech() {
  stopSpeaking()
  if (callActive.value) queueVoiceListening()
}

function replayLastResponse() {
  if (!replayableVoiceResponse.value || !ttsSupported.value) return
  callError.value = ''
  clearTtsError()
  clearSpeechError()
  abortListening()
  speakResponse(replayableVoiceResponse.value, lastAssistantEntry.value?.id || 'iot-response')
}

async function retryVoiceCall() {
  callError.value = ''
  clearTtsError()
  clearSpeechError()
  if (!callActive.value) {
    await startVoiceCall()
    return
  }

  if (lastAssistantEntry.value?.status === 'error') {
    retryMessage(lastAssistantEntry.value)
    return
  }
  beginVoiceListening()
}

async function handleVoiceTranscript({ text, sessionId }) {
  if (!callActive.value || currentPage.value !== 'voice' || processedVoiceSessions.has(sessionId)) return
  processedVoiceSessions.add(sessionId)
  if (processedVoiceSessions.size > 50) {
    processedVoiceSessions.delete(processedVoiceSessions.values().next().value)
  }

  const submitted = sendMessage(text, { source: 'voice' })
  if (!submitted) processedVoiceSessions.delete(sessionId)
}

function historyBefore(conversation, userMessageId) {
  const index = conversation.messages.findIndex((message) => message.id === userMessageId)
  if (index < 0) return []
  return conversation.messages
    .slice(0, index)
    .filter(
      (message) =>
        message.status === 'completed' &&
        ['user', 'assistant'].includes(message.role) &&
        message.content.trim(),
    )
    .map(({ role, content }) => ({ role, content }))
    .slice(-100)
}

function toolAction(toolName) {
  const tool = String(toolName || '').toLowerCase()
  if (tool.includes('web') || tool.includes('search')) return 'Mencari informasi'
  if (tool.includes('read') || tool.includes('list')) return 'Membaca file'
  if (tool.includes('write') || tool.includes('edit') || tool.includes('patch')) {
    return 'Memperbarui file'
  }
  if (tool.includes('terminal') || tool.includes('command') || tool.includes('exec')) {
    return 'Menjalankan perintah'
  }
  if (tool.includes('delete') || tool.includes('remove')) return 'Membersihkan file'
  return 'Menjalankan alat'
}

function progressLabel(event) {
  const action = toolAction(event.tool)
  const detail = event.label && event.label !== event.tool ? `: ${event.label}` : ''
  return `${action}${detail}`
}

async function requestReply(
  conversationId,
  userMessageId,
  assistantMessageId,
  { autoSpeak = false, requestId = assistantMessageId } = {},
) {
  const conversation = getConversation(conversationId)
  const userMessage = conversation?.messages.find((message) => message.id === userMessageId)
  const assistantMessage = conversation?.messages.find(
    (message) => message.id === assistantMessageId,
  )
  if (!conversation || !userMessage || !assistantMessage || pendingConversationIds.has(conversationId)) return

  const controller = new AbortController()
  controllers.set(assistantMessageId, { conversationId, controller })
  pendingConversationIds.add(conversationId)
  const voiceRun = voiceStartRequest
  const canSpeak = () => autoSpeak && voiceRun === voiceStartRequest && callActive.value &&
    currentPage.value === 'voice' && activeConversationId.value === conversationId
  let resumeWithoutSpeech = false
  let finalReply = ''
  let streamFailure = ''
  let renderTimer = null

  function flushStreamContent() {
    if (renderTimer) window.clearTimeout(renderTimer)
    renderTimer = null
    if (!finalReply) return
    updateMessage(conversationId, assistantMessageId, {
      content: finalReply,
      status: 'streaming',
      progress: 'Menyusun jawaban...',
    })
  }

  function scheduleContentRender() {
    if (renderTimer) return
    renderTimer = window.setTimeout(flushStreamContent, 50)
  }

  function handleStreamEvent(event) {
    if (event.type === 'model') {
      updateMessage(conversationId, assistantMessageId, {
        modelLabel: `Default · ${modelLabel(event.provider, event.model)}`,
      })
      return
    }

    if (event.type === 'delta') {
      finalReply += event.content || ''
      scheduleContentRender()
      return
    }

    if (event.type === 'reasoning') {
      updateMessage(conversationId, assistantMessageId, {
        progress: 'Sedang menganalisis tugas...',
      })
      return
    }

    if (event.type === 'status') {
      updateMessage(conversationId, assistantMessageId, {
        progress: event.message || 'Hermes sedang mengerjakan tugas...',
      })
      return
    }

    if (event.type === 'tool') {
      const assistant = getConversation(conversationId)?.messages.find(
        (message) => message.id === assistantMessageId,
      )
      const activities = [...(assistant?.activities || [])]
      const activityId = event.tool_call_id || `${event.tool}-${activities.length}`
      const existingIndex = activities.findIndex((activity) => activity.id === activityId)
      const activity = {
        id: activityId,
        label: progressLabel(event),
        status: event.status === 'completed' ? 'completed' : 'running',
      }
      if (existingIndex >= 0) activities.splice(existingIndex, 1, activity)
      else activities.push(activity)
      updateMessage(conversationId, assistantMessageId, {
        activities: activities.slice(-6),
        progress:
          activity.status === 'completed'
            ? 'Langkah selesai. Melanjutkan tugas...'
            : `${activity.label}...`,
      })
      return
    }

    if (event.type === 'approval') {
      updateMessage(conversationId, assistantMessageId, {
        progress: 'Menunggu persetujuan untuk tindakan sensitif...',
        approval: {
          runId: event.run_id,
          requestId: event.request_id,
          executionGeneration: event.execution_generation,
          command: event.command,
          choices: event.choices,
          submitting: false,
        },
      })
      return
    }

    if (event.type === 'finish' && ['error', 'cancelled'].includes(event.finish_reason)) {
      streamFailure = event.error || `Hermes stopped with status: ${event.finish_reason}`
    }
  }

  try {
    await sendChatStream({
      message: userMessage.content,
      conversationId,
      requestId,
      history: historyBefore(conversation, userMessageId),
      model: assistantMessage.model,
      provider: assistantMessage.provider,
      signal: controller.signal,
      onEvent: handleStreamEvent,
    })
    flushStreamContent()
    if (streamFailure) throw new Error(streamFailure)
    if (!finalReply.trim()) throw new Error('Hermes completed the task without a text response.')
    updateMessage(conversationId, assistantMessageId, {
      content: finalReply,
      status: 'completed',
      error: null,
      progress: null,
      approval: null,
    })
    if (canSpeak()) {
      voiceLastResponse.value = finalReply
      resumeWithoutSpeech = !speakResponse(finalReply, assistantMessageId)
    }
  } catch (error) {
    if (error.code === 'ERR_CANCELED') return
    let message = error.message || 'The response failed. Please try again.'
    if (error.status === 422 && message === 'The selected Hermes model is no longer available') {
      if (modelSelection.value.provider === assistantMessage.provider && modelSelection.value.model === assistantMessage.model) {
        selectHermesModel(null, { notify: false })
      }
      refreshHermesModels()
      message = 'That model is no longer available. Retry to use the current model selection.'
    }
    updateMessage(conversationId, assistantMessageId, {
      content: '',
      status: 'error',
      error: message,
    })
    if (canSpeak()) callError.value = message
    showToast(message)
  } finally {
    if (renderTimer) window.clearTimeout(renderTimer)
    controllers.delete(assistantMessageId)
    pendingConversationIds.delete(conversationId)
    if (resumeWithoutSpeech) queueVoiceListening()
  }
}

function sendMessage(text, { source = 'text' } = {}) {
  text = text.trim()
  if (!isAdmin.value || !text) return false
  if (text.length > maxMessageLength.value) {
    const message = `Keep your message under ${maxMessageLength.value.toLocaleString()} characters.`
    if (source === 'voice') callError.value = message
    else showToast(message)
    return false
  }
  const conversation = activeConversation.value || startNewConversation()
  if (pendingConversationIds.has(conversation.id)) return false
  if (isSpeaking.value) stopSpeaking()

  const userMessage = addMessage(conversation.id, {
    role: 'user',
    content: text,
    status: 'completed',
    inputMode: source,
  })
  titleFromMessage(conversation.id, text)
  const assistantMessage = addMessage(conversation.id, {
    role: 'assistant',
    content: '',
    status: 'loading',
    inputMode: source,
    progress: 'Memahami permintaan...',
    activities: [],
    approval: null,
    provider: modelSelection.value.provider,
    model: modelSelection.value.model,
    modelLabel: selectedModelLabel.value,
  })
  requestReply(conversation.id, userMessage.id, assistantMessage.id, {
    autoSpeak: source === 'voice',
  })
  return true
}

function retryMessage(message) {
  const conversation = activeConversation.value
  if (!conversation || pendingConversationIds.has(conversation.id)) return
  const messageIndex = conversation.messages.findIndex((item) => item.id === message.id)
  const userMessage = conversation.messages[messageIndex - 1]
  if (!userMessage || userMessage.role !== 'user') {
    showToast('The original message is no longer available.')
    return
  }
  updateMessage(conversation.id, message.id, {
    status: 'loading',
    error: null,
    content: '',
    progress: 'Mencoba kembali tugas...',
    activities: [],
    approval: null,
    provider: modelSelection.value.provider,
    model: modelSelection.value.model,
    modelLabel: selectedModelLabel.value,
  })
  requestReply(conversation.id, userMessage.id, message.id, {
    autoSpeak: message.inputMode === 'voice',
    requestId: createId(),
  })
}

async function resetDemoIncident() {
  const confirmed = await confirmAction({
    title: 'Reset insiden demo?',
    text: 'Sistem akan dikembalikan ke NORMAL. Jangan gunakan saat insiden nyata masih berlangsung.',
    confirmText: 'Reset ke NORMAL',
  })
  if (!confirmed) return
  try {
    await resetIotDemo()
    showToast('Reset demo dikirim. Menunggu konfirmasi NORMAL dari monitor VPS.')
  } catch {
    // Safe error details are rendered by the monitoring page.
  }
}

async function refreshMonitoring() {
  await Promise.all([refreshIotStatus(), refreshVpsMetrics()])
}

async function resolveApproval(message, choice) {
  const approval = message.approval
  const conversation = activeConversation.value
  if (!approval || !conversation || approval.submitting) return
  if (
    !approval.runId ||
    !approval.requestId ||
    !Number.isInteger(approval.executionGeneration)
  ) {
    showToast('Hermes returned an incomplete approval request.')
    return
  }

  updateMessage(conversation.id, message.id, {
    approval: { ...approval, submitting: true },
    progress: choice === 'once' ? 'Mengirim persetujuan...' : 'Menolak tindakan...',
  })
  try {
    await submitChatApproval({
      runId: approval.runId,
      requestId: approval.requestId,
      executionGeneration: approval.executionGeneration,
      choice,
    })
    updateMessage(conversation.id, message.id, {
      approval: null,
      progress:
        choice === 'once'
          ? 'Disetujui. Hermes melanjutkan pekerjaan...'
          : 'Tindakan ditolak. Hermes sedang menyesuaikan jawaban...',
    })
  } catch (error) {
    updateMessage(conversation.id, message.id, {
      approval: { ...approval, submitting: false },
      progress: 'Persetujuan gagal dikirim. Silakan coba lagi.',
    })
    showToast(error.message || 'Could not submit the approval.')
  }
}

async function scrollToLatest(behavior = 'smooth') {
  await nextTick()
  const element = document.querySelector('[data-message-scroller]')
  if (element) element.scrollTo({ top: element.scrollHeight, behavior })
}

watch(
  () =>
    activeConversation.value?.messages
      .map((message) => `${message.id}:${message.status}:${message.content.length}`)
      .join('|'),
  () => scrollToLatest(),
  { flush: 'post' },
)

watch(activeConversationId, () => scrollToLatest('auto'))
watch(storageError, (message) => {
  if (message) showToast(message)
})
watch(ttsSpeechError, (message) => {
  if (!message) return
  showToast(message)
})
watch(voiceIsProcessing, (loading) => {
  if (loading && isListening.value) abortListening()
})
watch(isSpeaking, (speaking, wasSpeaking) => {
  if (wasSpeaking && !speaking && callActive.value && !callMuted.value && !voiceError.value) {
    queueVoiceListening()
  }
})
watch(currentPage, (page, previousPage) => {
  if (previousPage === 'voice' && page !== 'voice') endVoiceCall()
  enforcePageAccess()
})
watch(() => currentUser.value?.role, enforcePageAccess)
watch([iotDeviceOnline, () => iotReading(iotStatus)], ([online, { activity, area, event }], [wasOnline, previous]) => {
  if (!online || activity !== 'ABNORMAL') {
    if (toast.value?.tone === 'alert') toast.value = null
    return
  }
  if (event?.event_id && (!wasOnline || event.event_id !== previous.event?.event_id)) {
    const sourceIp = event.source_ip ? ` · IP ${event.source_ip}` : ''
    showToast(`[${event.severity.toUpperCase()}] ${event.message} · ${event.area}${sourceIp}`, {
      duration: 12_000, tone: 'alert',
    })
  } else if (!wasOnline || previous.activity !== 'ABNORMAL' || previous.area !== area) {
    showToast(`Peringatan: aktivitas abnormal terdeteksi di ${area || 'area yang tidak diketahui'}.`, {
      duration: 10_000, tone: 'alert',
    })
  }
})

onMounted(async () => {
  window.addEventListener('vistra:unauthorized', handleUnauthorized)
  try {
    const config = await getPublicConfig()
    appName.value = config.app_name || 'IMAJIN'
    maxMessageLength.value = config.max_message_length || 65_536
  } catch {
    // Authentication below reports backend availability when needed.
  }

  try {
    currentUser.value = await getCurrentUser()
    authState.value = 'authenticated'
    startIot()
    if (currentUser.value.role === 'admin') refreshHermesModels()
  } catch (error) {
    currentUser.value = null
    authState.value = 'anonymous'
    if (error.status !== 401) authError.value = error.message || 'Cannot reach the backend.'
  }
  enforcePageAccess()
})

onBeforeUnmount(() => {
  window.removeEventListener('vistra:unauthorized', handleUnauthorized)
  stopIot()
  clearTimeout(toastTimer)
  clearRelistenTimer()
  abortPendingRequests()
})
</script>

<template>
  <div class="h-[100dvh] overflow-hidden bg-canvas text-copy">
    <div v-if="authState === 'checking'" class="flex h-full items-center justify-center">
      <LoaderCircle :size="24" class="animate-spin text-brand-600 dark:text-brand-400" aria-label="Checking session" />
    </div>

    <LoginPage
      v-else-if="!currentUser"
      :app-name="appName"
      :theme="theme"
      :loading="loginPending"
      :error="authError"
      @login="handleLogin"
      @toggle-theme="toggleTheme"
    />

    <BackupDownloadsPage
      v-else-if="currentPage === 'backups' && isAdmin"
      :conversations="conversations"
      :active-id="activeConversationId"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :current-user="currentUser"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-chat="openChatPage"
      @open-voice="openVoicePage"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
    />

    <UserManagementPage
      v-else-if="currentPage === 'users' && isAdmin"
      :conversations="conversations"
      :active-id="activeConversationId"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :current-user="currentUser"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-chat="openChatPage"
      @open-voice="openVoicePage"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
      @current-user-updated="currentUser = $event"
    />

    <SecurityPage
      v-else-if="currentPage.startsWith('security-') && isAdmin"
      :section="currentPage"
      :conversations="conversations"
      :active-id="activeConversationId"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :current-user="currentUser"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-chat="openChatPage"
      @open-voice="openVoicePage"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
    />

    <NetworkMonitoringPage
      v-else-if="currentPage === 'network'"
      :conversations="conversations"
      :active-id="activeConversationId"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :current-user="currentUser"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-chat="openChatPage"
      @open-voice="openVoicePage"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
    />

    <VpsMonitoringPage
      v-else-if="currentPage === 'vps'"
      :conversations="conversations"
      :active-id="activeConversationId"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :current-user="currentUser"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-chat="openChatPage"
      @open-voice="openVoicePage"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
    />

    <ChatPage
      v-else-if="currentPage === 'chat' && isAdmin"
      :conversations="conversations"
      :active-conversation="activeConversation"
      :active-id="activeConversationId"
      :title="currentTitle"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :is-loading="Boolean(activeIsLoading)"
      :max-message-length="maxMessageLength"
      :current-user="currentUser"
      :model-catalog="modelCatalog"
      :model-selection="modelSelection"
      :model-loading="modelCatalogLoading"
      :model-error="modelCatalogError"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-voice="openVoicePage"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @send="sendMessage"
      @retry="retryMessage"
      @approve="resolveApproval($event.message, $event.choice)"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
      @select-model="selectHermesModel"
      @refresh-models="refreshHermesModels({ force: true })"
    />

    <VoiceCallPage
      v-else-if="currentPage === 'voice'"
      :app-name="appName"
      :conversations="conversations"
      :active-id="activeConversationId"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :call-active="callActive"
      :voice-supported="voiceRecognitionSupported"
      :microphone-permission="microphonePermission"
      :microphone-permission-pending="microphonePermissionPending"
      :tts-supported="ttsSupported"
      :is-listening="isListening"
      :is-processing="voiceIsProcessing"
      :is-speaking="isSpeaking"
      :is-muted="callMuted"
      :voice-error="voiceError"
      :playback-error="ttsSpeechError"
      :transcript="voiceTranscript"
      :last-assistant-message="replayableVoiceResponse"
      :pending-approval="lastAssistantEntry?.approval || null"
      :current-user="currentUser"
      :model-catalog="modelCatalog"
      :model-selection="modelSelection"
      :model-loading="modelCatalogLoading"
      :model-error="modelCatalogError"
      @back="openChatPage"
      @start-call="startVoiceCall"
      @end-call="endVoiceCall"
      @toggle-microphone="toggleCallMicrophone"
      @stop-speaking="stopCallSpeech"
      @retry="retryVoiceCall"
      @replay="replayLastResponse"
      @approve="resolveApproval(lastAssistantEntry, $event)"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @open-devices="openDevicesPage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
      @select-model="selectHermesModel"
      @refresh-models="refreshHermesModels({ force: true })"
    />

    <DevicesPage
      v-else
      :conversations="conversations"
      :active-id="activeConversationId"
      :app-name="appName"
      :theme="theme"
      :sidebar-collapsed="sidebarCollapsed"
      :mobile-sidebar-open="mobileSidebarOpen"
      :status="iotStatus"
      :device-online="iotDeviceOnline"
      :reset-pending="iotResetPending"
      :socket-state="iotSocketState"
      :error="iotError"
      :current-user="currentUser"
      @open-sidebar="mobileSidebarOpen = true"
      @close-sidebar="mobileSidebarOpen = false"
      @new-chat="newChat"
      @select-chat="selectChat"
      @delete-chat="deleteChat"
      @toggle-theme="toggleTheme"
      @toggle-sidebar="toggleSidebar"
      @open-chat="openChatPage"
      @open-voice="openVoicePage"
      @open-network="openNetworkPage"
      @open-vps="openVpsPage"
      @reset-demo="resetDemoIncident"
      @refresh="refreshMonitoring().catch(() => {})"
      @clear-error="clearIotError"
      @open-users="openUsersPage"
      @open-security="openSecurityPage"
      @logout="handleLogout"
    />

    <Transition name="toast">
      <div
        v-if="toast"
        class="fixed right-4 top-4 z-[60] flex max-w-[calc(100vw-2rem)] items-start gap-3 rounded-2xl border p-4 text-sm shadow-soft sm:max-w-sm"
        :class="statusSurface[toast.tone]"
        :role="toast.tone === 'alert' ? 'alert' : 'status'"
      >
        <component :is="toast.tone === 'alert' ? AlertCircle : Info" :size="18" class="mt-0.5 shrink-0" aria-hidden="true" />
        <span class="min-w-0 flex-1">{{ toast.message }}</span>
        <button
          type="button"
          class="opacity-75 hover:opacity-100"
          aria-label="Tutup notifikasi"
          @click="toast = null"
        >
          <X :size="16" />
        </button>
      </div>
    </Transition>
  </div>
</template>
