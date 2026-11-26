import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { getIotStatus, getIotWebSocketUrl, getVpsMetrics, resetIotDemo } from '../services/api'

export function useIotDevice({ autoStart = true } = {}) {
  const status = reactive({
    device: 'esp8266',
    connection: 'unknown',
    led: 'UNKNOWN',
    buzzer: 'UNKNOWN',
    red_led: 'UNKNOWN',
    green_led: 'UNKNOWN',
    activity: 'UNKNOWN',
    area: null,
    alert: false,
    security_event: null,
    last_updated: null,
    mqtt_connection: 'not_configured',
    version: 0,
  })
  const socketState = ref('disconnected')
  const hasLiveStatus = ref(false)
  const lastError = ref('')
  const resetPending = ref(false)
  const vpsMetrics = reactive({
    latest: null,
    history: [],
  })

  let socket = null
  let reconnectTimer = null
  let heartbeatTimer = null
  let reconnectAttempts = 0
  let stopped = true
  let started = false

  const deviceOnline = computed(
    () =>
      status.connection === 'online' &&
      status.mqtt_connection === 'connected' &&
      hasLiveStatus.value,
  )

  function applyStatus(nextStatus) {
    if (!nextStatus || typeof nextStatus !== 'object') return
    for (const key of [
      'device',
      'connection',
      'led',
      'buzzer',
      'red_led',
      'green_led',
      'activity',
      'area',
      'alert',
      'security_event',
      'last_updated',
      'mqtt_connection',
      'version',
    ]) {
      if (key in nextStatus) status[key] = nextStatus[key]
    }
  }

  function applyMetrics(nextMetrics) {
    if (!nextMetrics || typeof nextMetrics !== 'object') return
    if (Array.isArray(nextMetrics.history)) {
      const history = nextMetrics.history.filter(
        (sample) => sample && typeof sample === 'object' && sample.timestamp,
      )
      vpsMetrics.history.splice(0, vpsMetrics.history.length, ...history.slice(-288))
      vpsMetrics.latest = nextMetrics.latest || history.at(-1) || null
      return
    }

    const sample = nextMetrics.latest
    if (!sample || typeof sample !== 'object' || !sample.timestamp) return
    const existingIndex = vpsMetrics.history.findIndex(
      (entry) => entry.timestamp === sample.timestamp,
    )
    if (existingIndex >= 0) vpsMetrics.history.splice(existingIndex, 1, sample)
    else vpsMetrics.history.push(sample)
    if (vpsMetrics.history.length > 288) {
      vpsMetrics.history.splice(0, vpsMetrics.history.length - 288)
    }
    vpsMetrics.latest = sample
  }

  async function refreshStatus({ quiet = false } = {}) {
    try {
      const latest = await getIotStatus()
      // The socket sends a snapshot on connect. Don't overwrite it with a delayed REST read.
      if (!stopped && !hasLiveStatus.value) applyStatus(latest)
      if (!quiet) lastError.value = ''
      return latest
    } catch (error) {
      if (!quiet) lastError.value = error.message
      throw error
    }
  }

  async function refreshVpsMetrics({ quiet = false } = {}) {
    try {
      const latest = await getVpsMetrics()
      applyMetrics(latest)
      if (!quiet) lastError.value = ''
      return latest
    } catch (error) {
      if (!quiet) lastError.value = error.message
      throw error
    }
  }

  async function resetDemo() {
    if (resetPending.value) return null
    resetPending.value = true
    lastError.value = ''
    try {
      return await resetIotDemo()
    } catch (error) {
      lastError.value = error.message || 'Reset demo gagal dikirim.'
      throw error
    } finally {
      resetPending.value = false
    }
  }

  function clearTimers() {
    window.clearTimeout(reconnectTimer)
    window.clearInterval(heartbeatTimer)
    reconnectTimer = null
    heartbeatTimer = null
  }

  function scheduleReconnect() {
    if (stopped || reconnectTimer) return
    const delay = Math.min(1_000 * 2 ** reconnectAttempts, 10_000)
    reconnectAttempts += 1
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = null
      connectWebSocket()
    }, delay)
  }

  function connectWebSocket() {
    if (stopped || socket?.readyState === WebSocket.OPEN || socket?.readyState === WebSocket.CONNECTING) {
      return
    }
    socketState.value = 'connecting'
    let connection
    try {
      connection = new WebSocket(getIotWebSocketUrl())
    } catch {
      socketState.value = 'disconnected'
      scheduleReconnect()
      return
    }
    socket = connection
    connection.onopen = () => {
      if (socket !== connection) return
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
    connection.onmessage = (event) => {
      if (socket !== connection) return
      try {
        const message = JSON.parse(event.data)
        if (message.type === 'device_status' && message.data && typeof message.data === 'object') {
          applyStatus(message.data)
          hasLiveStatus.value = true
        }
        if (message.type === 'vps_metrics') applyMetrics(message.data)
      } catch {
        // Ignore malformed frames and keep the real-time connection alive.
      }
    }
    connection.onerror = () => connection.close()
    connection.onclose = (event) => {
      if (socket !== connection) return
      socket = null
      hasLiveStatus.value = false
      window.clearInterval(heartbeatTimer)
      heartbeatTimer = null
      socketState.value = 'disconnected'
      if (
        event.code === 1008 &&
        /authentication required|session expired/i.test(event.reason || '')
      ) {
        window.dispatchEvent(new CustomEvent('vistra:unauthorized'))
        return
      }
      scheduleReconnect()
    }
  }

  function handleOnline() {
    reconnectAttempts = 0
    connectWebSocket()
    refreshStatus({ quiet: true }).catch(() => {})
    refreshVpsMetrics({ quiet: true }).catch(() => {})
  }

  function start() {
    if (started) return
    started = true
    stopped = false
    reconnectAttempts = 0
    refreshStatus({ quiet: true }).catch(() => {})
    refreshVpsMetrics({ quiet: true }).catch(() => {})
    connectWebSocket()
    window.addEventListener('online', handleOnline)
  }

  function stop() {
    if (!started && stopped) return
    started = false
    stopped = true
    clearTimers()
    window.removeEventListener('online', handleOnline)
    if (socket) {
      socket.onclose = null
      socket.close()
      socket = null
    }
    socketState.value = 'disconnected'
    hasLiveStatus.value = false
  }

  onMounted(() => {
    if (autoStart) start()
  })

  onBeforeUnmount(stop)

  return {
    status,
    vpsMetrics,
    socketState,
    lastError,
    resetPending,
    deviceOnline,
    refreshStatus,
    refreshVpsMetrics,
    resetDemo,
    start,
    stop,
    clearError: () => {
      lastError.value = ''
    },
  }
}
