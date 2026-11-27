import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 190_000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
})

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')

function notifyUnauthorized(status) {
  if (status === 401) window.dispatchEvent(new CustomEvent('vistra:unauthorized'))
}

function friendlyResponseError(status, detail) {
  notifyUnauthorized(status)
  const error = new Error(
    typeof detail === 'string' && detail
      ? detail
      : status
        ? `Request failed (${status}).`
        : 'Cannot reach the local backend. Make sure FastAPI is running.',
  )
  error.status = status
  return error
}

export async function sendChat({ message, conversationId, history, model, provider, signal }) {
  try {
    const { data } = await api.post(
      '/chat',
      {
        message,
        conversation_id: conversationId,
        history,
        model: model || null,
        provider: provider || null,
      },
      { signal },
    )
    return data
  } catch (error) {
    if (axios.isCancel(error) || error.code === 'ERR_CANCELED') {
      throw error
    }

    const detail = error.response?.data?.detail
    const messageText =
      typeof detail === 'string'
        ? detail
        : error.code === 'ECONNABORTED'
          ? 'The request timed out. Hermes may still be working.'
          : error.response
            ? `Request failed (${error.response.status}).`
            : 'Cannot reach the local backend. Make sure FastAPI is running.'

    const friendlyError = new Error(messageText)
    friendlyError.status = error.response?.status
    throw friendlyError
  }
}

export async function sendChatStream({
  message,
  conversationId,
  requestId,
  history,
  model,
  provider,
  signal,
  onEvent,
}) {
  let response
  try {
    response = await fetch(`${apiBaseUrl}/chat/stream`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify({
        message,
        conversation_id: conversationId,
        request_id: requestId,
        history,
        model: model || null,
        provider: provider || null,
      }),
      signal,
    })
  } catch (error) {
    if (error.name === 'AbortError') {
      error.code = 'ERR_CANCELED'
      throw error
    }
    throw friendlyResponseError(null)
  }

  if (!response.ok) {
    let detail
    try {
      detail = (await response.json()).detail
    } catch {
      detail = null
    }
    throw friendlyResponseError(response.status, detail)
  }
  if (!response.body) throw friendlyResponseError(response.status, 'Streaming is unavailable.')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let lineBuffer = ''
  let eventName = 'message'
  let dataLines = []
  let streamError = null

  function dispatchEvent() {
    if (!dataLines.length) {
      eventName = 'message'
      return
    }
    try {
      const payload = JSON.parse(dataLines.join('\n'))
      onEvent?.({ ...payload, event: eventName })
      if (payload.type === 'error') streamError = friendlyResponseError(null, payload.message)
    } catch {
      // Ignore malformed frames without terminating an otherwise healthy stream.
    }
    eventName = 'message'
    dataLines = []
  }

  function processLine(line) {
    if (!line) {
      dispatchEvent()
      return
    }
    if (line.startsWith(':')) return
    const separatorIndex = line.indexOf(':')
    const field = separatorIndex === -1 ? line : line.slice(0, separatorIndex)
    let value = separatorIndex === -1 ? '' : line.slice(separatorIndex + 1)
    if (value.startsWith(' ')) value = value.slice(1)
    if (field === 'event') eventName = value || 'message'
    else if (field === 'data') dataLines.push(value)
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      lineBuffer += decoder.decode(value || new Uint8Array(), { stream: !done })
      const lines = lineBuffer.split(/\r?\n/)
      lineBuffer = lines.pop() || ''
      for (const line of lines) processLine(line)
      if (done) break
    }
    if (lineBuffer) processLine(lineBuffer)
    dispatchEvent()
  } catch (error) {
    if (error.name === 'AbortError') {
      error.code = 'ERR_CANCELED'
      throw error
    }
    throw friendlyResponseError(null, 'The streaming connection was interrupted.')
  } finally {
    reader.releaseLock()
  }

  if (streamError) throw streamError
}

export async function submitChatApproval({
  runId,
  requestId,
  executionGeneration,
  choice,
}) {
  try {
    const { data } = await api.post('/chat/approval', {
      run_id: runId,
      request_id: requestId,
      execution_generation: executionGeneration,
      choice,
    })
    return data
  } catch (error) {
    const detail = error.response?.data?.detail
    throw friendlyResponseError(error.response?.status, detail)
  }
}

export async function getPublicConfig() {
  const { data } = await api.get('/config', { timeout: 5_000 })
  return data
}

export async function getHermesModels({ refresh = false } = {}) {
  try {
    const { data } = await api.get('/models', {
      params: refresh ? { refresh: true } : undefined,
      timeout: refresh ? 190_000 : 30_000,
    })
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function login({ username, password }) {
  try {
    const { data } = await api.post('/auth/login', { username, password })
    return data.user
  } catch (error) {
    const detail = error.response?.data?.detail
    throw friendlyResponseError(error.response?.status, detail)
  }
}

export async function logout() {
  try {
    await api.post('/auth/logout')
  } catch (error) {
    if (error.response?.status !== 401) throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function getCurrentUser() {
  try {
    const { data } = await api.get('/auth/me', { timeout: 8_000 })
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function getUsers() {
  try {
    const { data } = await api.get('/admin/users', { timeout: 8_000 })
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function createUser(payload) {
  try {
    const { data } = await api.post('/admin/users', payload)
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function updateUser(userId, payload) {
  try {
    const { data } = await api.patch(`/admin/users/${userId}`, payload)
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function resetUserPassword(userId, password) {
  try {
    await api.post(`/admin/users/${userId}/password`, { password })
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function deleteUser(userId) {
  try {
    await api.delete(`/admin/users/${userId}`)
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function getActiveSessions() {
  try {
    const { data } = await api.get('/admin/sessions', { timeout: 8_000 })
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function revokeActiveSession(sessionId) {
  try {
    await api.delete(`/admin/sessions/${sessionId}`)
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function revokeUserActiveSessions(userId) {
  try {
    const { data } = await api.delete(`/admin/sessions/users/${userId}`)
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function getBackupArchives() {
  try {
    const { data } = await api.get('/admin/backups', { timeout: 20_000 })
    return data.backups || []
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export function getBackupDownloadUrl(category, filename) {
  const encodedCategory = encodeURIComponent(category)
  const encodedFilename = encodeURIComponent(filename)
  return `${apiBaseUrl}/admin/backups/${encodedCategory}/${encodedFilename}/download`
}

export async function getHealth() {
  const { data } = await api.get('/health', { timeout: 8_000 })
  return data
}

function iotRequestError(error) {
  const detail = error.response?.data?.detail
  return friendlyResponseError(error.response?.status, detail)
}

export async function getIotStatus() {
  try {
    const { data } = await api.get('/iot/status', { timeout: 8_000 })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function getVpsMetrics() {
  try {
    const { data } = await api.get('/iot/metrics', { timeout: 8_000 })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function getVpsOverview(params = {}) {
  try {
    const { data } = await api.get('/vps/overview', { params, timeout: 8_000 })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function getVpsMetricsHistory(period = '24h', params = {}) {
  try {
    const { data } = await api.get('/vps/metrics', {
      params: { ...params, period },
      timeout: 12_000,
    })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function getMikrotikOverview(params = {}) {
  try {
    const { data } = await api.get('/mikrotik/overview', { params, timeout: 8_000 })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function getMikrotikMetricsHistory(period = '24h', params = {}) {
  try {
    const { data } = await api.get('/mikrotik/metrics', {
      params: { ...params, period },
      timeout: 12_000,
    })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function getFirewallPorts(target) {
  try {
    const { data } = await api.get(`/admin/ports/${target}`, { timeout: 35_000 })
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function getVpsListeners() {
  try {
    const { data } = await api.get('/admin/ports/vps/listeners', { timeout: 8_000 })
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function setFirewallPort(target, { protocol, port }, state) {
  try {
    const { data } = await api.patch(
      `/admin/ports/${target}/${protocol}/${port}`, { state }, { timeout: 35_000 },
    )
    return data
  } catch (error) {
    throw friendlyResponseError(error.response?.status, error.response?.data?.detail)
  }
}

export async function reportIotActivity({ activity, area }) {
  try {
    const { data } = await api.post('/iot/activity', { activity, area }, { timeout: 15_000 })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export async function resetIotDemo() {
  try {
    const { data } = await api.post('/iot/reset-demo', null, { timeout: 15_000 })
    return data
  } catch (error) {
    throw iotRequestError(error)
  }
}

export function getIotWebSocketUrl() {
  const apiUrl = new URL(apiBaseUrl, window.location.origin)
  apiUrl.protocol = apiUrl.protocol === 'https:' ? 'wss:' : 'ws:'
  apiUrl.pathname = `${apiUrl.pathname.replace(/\/api\/?$/, '').replace(/\/$/, '')}/ws/iot`
  apiUrl.search = ''
  apiUrl.hash = ''
  return apiUrl.toString()
}

function securityRequestError(error) {
  return friendlyResponseError(error.response?.status, error.response?.data?.detail)
}

export async function getSecurityOverview() {
  try {
    const { data } = await api.get('/security/overview', { timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function getSecurityEvents(params = {}) {
  try {
    const { data } = await api.get('/security/events', { params, timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function getSecurityIncidents(params = {}) {
  try {
    const { data } = await api.get('/security/incidents', { params, timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function getSecurityIncident(incidentId) {
  try {
    const { data } = await api.get(`/security/incidents/${incidentId}`, { timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function generateSecurityIncidentGuidance(incidentId) {
  try {
    const { data } = await api.post(
      `/security/incidents/${incidentId}/guidance`,
      null,
      { timeout: 190_000 },
    )
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function updateSecurityIncident(incidentId, payload) {
  try {
    const { data } = await api.patch(`/security/incidents/${incidentId}`, payload)
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function getDetectionRules() {
  try {
    const { data } = await api.get('/security/rules', { timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function updateDetectionRule(ruleId, payload) {
  try {
    const { data } = await api.patch(`/security/rules/${encodeURIComponent(ruleId)}`, payload)
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function getSecurityLogs(params = {}) {
  try {
    const { data } = await api.get('/security/logs', { params, timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export async function getSecurityHealth() {
  try {
    const { data } = await api.get('/security/health', { timeout: 8_000 })
    return data
  } catch (error) {
    throw securityRequestError(error)
  }
}

export function getSecurityWebSocketUrl() {
  const apiUrl = new URL(apiBaseUrl, window.location.origin)
  apiUrl.protocol = apiUrl.protocol === 'https:' ? 'wss:' : 'ws:'
  apiUrl.pathname = `${apiUrl.pathname.replace(/\/api\/?$/, '').replace(/\/$/, '')}/ws/security`
  apiUrl.search = ''
  apiUrl.hash = ''
  return apiUrl.toString()
}
