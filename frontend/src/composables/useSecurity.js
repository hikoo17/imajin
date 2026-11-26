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
  let telemetryRequest = 0
  let panelsNeedRefresh = false

  async function loadTelemetry() {
    const request = ++telemetryRequest
    const results = await Promise.allSettled([getSecurityOverview(), getSecurityHealth()])
    if (request !== telemetryRequest || stopped) return
    // Update together; a failed read must not leave a previously confirmed status on screen.
    overview.value = results[0].status === 'fulfilled' ? results[0].value : null
    health.value = results[1].status === 'fulfilled' ? results[1].value : null
    const failure = results.find((result) => result.status === 'rejected')
    if (failure) throw failure.reason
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

  async function refresh({ quiet = false } = {}) {
    if (!quiet) loading.value = true
    const results = await Promise.allSettled([
      loadTelemetry(),
      loadRules({ quiet: true }),
    ])
    if (!quiet) {
      loading.value = false
      const failure = results.find((result) => result.status === 'rejected')
      error.value = failure ? failure.reason?.message || 'Security data could not be loaded.' : ''
    }
    revision.value += 1
  }

  function scheduleDataRefresh(refreshPanels = false) {
    panelsNeedRefresh ||= refreshPanels
    if (refreshTimer) return
    refreshTimer = window.setTimeout(() => {
      refreshTimer = null
      if (panelsNeedRefresh) revision.value += 1
      panelsNeedRefresh = false
      loadTelemetry().catch(() => {})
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
      if (socketState.value !== 'connected') {
        refresh({ quiet: true }).catch(() => {})
      } else {
        // Collector heartbeats can expire without a new WebSocket event.
        loadTelemetry().catch(() => {})
      }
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
      if (reconnectAttempts) scheduleDataRefresh(true)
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
        if (message.type === 'collector_health') scheduleDataRefresh()
        if (message.type === 'rule_sync') loadRules({ quiet: true }).catch(() => {})
        if (['security_event', 'security_incident'].includes(message.type)) scheduleDataRefresh(true)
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
