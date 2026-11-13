import { onBeforeUnmount, onMounted, ref } from 'vue'
import {
  getDetectionRules,
  getSecurityHealth,
  getSecurityOverview,
  getSecurityWebSocketUrl,
  updateDetectionRule,
} from '../services/api'

export function useSecurity() {
  const overview = ref(null)
  const rules = ref([])
  const health = ref(null)
  const loading = ref(true)
  const error = ref('')
  const socketState = ref('disconnected')
  const revision = ref(0)
  const savingRuleId = ref(null)

  let socket = null
  let stopped = false
  let reconnectTimer = null
  let heartbeatTimer = null
  let fallbackTimer = null
  let refreshTimer = null
  let reconnectAttempts = 0

  async function loadOverview({ quiet = false } = {}) {
    try {
      overview.value = await getSecurityOverview()
      if (!quiet) error.value = ''
    } catch (requestError) {
      if (!quiet) error.value = requestError.message
      throw requestError
    }
  }

  async function loadRules({ quiet = false } = {}) {
    try {
      rules.value = await getDetectionRules()
      if (!quiet) error.value = ''
    } catch (requestError) {
      if (!quiet) error.value = requestError.message
      throw requestError
    }
  }

  async function loadHealth({ quiet = false } = {}) {
    try {
      health.value = await getSecurityHealth()
      if (!quiet) error.value = ''
    } catch (requestError) {
      if (!quiet) error.value = requestError.message
      throw requestError
    }
  }

  async function refresh({ quiet = false } = {}) {
    if (!quiet) loading.value = true
    const results = await Promise.allSettled([
      loadOverview({ quiet }),
      loadRules({ quiet: true }),
      loadHealth({ quiet: true }),
    ])
    if (!quiet) {
      loading.value = false
      const failure = results.find((result) => result.status === 'rejected')
      if (failure) error.value = failure.reason?.message || 'Security data could not be loaded.'
    }
    revision.value += 1
  }

  function scheduleDataRefresh() {
    if (refreshTimer) return
    refreshTimer = window.setTimeout(() => {
      refreshTimer = null
      revision.value += 1
      loadOverview({ quiet: true }).catch(() => {})
    }, 500)
  }

  function clearSocketTimers() {
    window.clearTimeout(reconnectTimer)
    window.clearInterval(heartbeatTimer)
    reconnectTimer = null
    heartbeatTimer = null
  }

  function startFallback() {
    if (fallbackTimer) return
    fallbackTimer = window.setInterval(() => {
      if (socketState.value !== 'connected') refresh({ quiet: true }).catch(() => {})
    }, 30_000)
  }

  function scheduleReconnect() {
    if (stopped || reconnectTimer) return
    const delay = Math.min(1_000 * 2 ** reconnectAttempts, 15_000)
    reconnectAttempts += 1
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null
      connect()
    }, delay)
  }

  function connect() {
    if (stopped || socket?.readyState === WebSocket.OPEN || socket?.readyState === WebSocket.CONNECTING) return
    socketState.value = 'connecting'
    let connection
    try {
      connection = new WebSocket(getSecurityWebSocketUrl())
    } catch {
      socketState.value = 'disconnected'
      scheduleReconnect()
      return
    }
    socket = connection
    connection.onopen = () => {
      reconnectAttempts = 0
      socketState.value = 'connected'
      window.clearInterval(heartbeatTimer)
      heartbeatTimer = window.setInterval(() => {
        if (connection.readyState !== WebSocket.OPEN) return
        try {
          connection.send('ping')
        } catch {
          connection.close()
        }
      }, 20_000)
    }
    connection.onmessage = (messageEvent) => {
      try {
        const message = JSON.parse(messageEvent.data)
        if (message.type === 'security_event' && overview.value) {
          const existing = overview.value.recent_events || []
          overview.value.recent_events = [message.data, ...existing.filter((item) => item.event_uid !== message.data.event_uid)].slice(0, 20)
        }
        if (message.type === 'collector_health') loadHealth({ quiet: true }).catch(() => {})
        if (message.type === 'rule_sync') loadRules({ quiet: true }).catch(() => {})
        if (['security_event', 'security_incident'].includes(message.type)) scheduleDataRefresh()
      } catch {
        // Ignore malformed frames without interrupting the authenticated feed.
      }
    }
    connection.onerror = () => connection.close()
    connection.onclose = (closeEvent) => {
      if (socket === connection) socket = null
      window.clearInterval(heartbeatTimer)
      heartbeatTimer = null
      socketState.value = 'disconnected'
      if (closeEvent.code === 1008 && /authentication|required|session expired/i.test(closeEvent.reason || '')) {
        window.dispatchEvent(new CustomEvent('vistra:unauthorized'))
        return
      }
      scheduleReconnect()
    }
  }

  async function saveRule(ruleId, payload) {
    if (savingRuleId.value) return null
    savingRuleId.value = ruleId
    error.value = ''
    try {
      const updated = await updateDetectionRule(ruleId, payload)
      const index = rules.value.findIndex((rule) => rule.id === ruleId)
      if (index >= 0) rules.value.splice(index, 1, updated)
      return updated
    } catch (requestError) {
      error.value = requestError.message
      throw requestError
    } finally {
      savingRuleId.value = null
    }
  }

  function handleOnline() {
    reconnectAttempts = 0
    connect()
    refresh({ quiet: true }).catch(() => {})
  }

  onMounted(() => {
    stopped = false
    refresh().catch(() => {})
    connect()
    startFallback()
    window.addEventListener('online', handleOnline)
  })

  onBeforeUnmount(() => {
    stopped = true
    clearSocketTimers()
    window.clearInterval(fallbackTimer)
    window.clearTimeout(refreshTimer)
    fallbackTimer = null
    refreshTimer = null
    window.removeEventListener('online', handleOnline)
    if (socket) {
      socket.onclose = null
      socket.close()
      socket = null
    }
  })

  return {
    overview,
    rules,
    health,
    loading,
    error,
    socketState,
    revision,
    savingRuleId,
    refresh,
    loadRules,
    saveRule,
    clearError: () => {
      error.value = ''
    },
  }
}
