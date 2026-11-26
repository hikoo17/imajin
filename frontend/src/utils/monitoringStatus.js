export const statusSurface = {
  normal: 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300',
  warning: 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300',
  alert: 'border-red-200 bg-red-50 text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-300',
  neutral: 'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300',
}

export const statusText = {
  normal: 'text-emerald-700 dark:text-emerald-300',
  warning: 'text-amber-700 dark:text-amber-300',
  alert: 'text-red-700 dark:text-red-300',
  neutral: 'text-slate-600 dark:text-slate-400',
}

export const statusDot = {
  normal: 'bg-emerald-600 dark:bg-emerald-400',
  warning: 'bg-amber-500 dark:bg-amber-400',
  alert: 'bg-red-600 dark:bg-red-400',
  neutral: 'bg-slate-400 dark:bg-slate-500',
}

const unavailable = {
  label: 'BELUM DIKETAHUI', tone: 'neutral',
  description: 'Data keamanan terbaru belum tersedia. Kondisi saat ini belum bisa dipastikan.',
}

export function securityPosture(overview, health, loading) {
  const status = overview?.security_status
  if (status === 'offline' || health?.status === 'offline') {
    return {
      label: 'COLLECTOR OFFLINE', tone: 'neutral',
      description: 'Tidak ada data terbaru dari collector. Kondisi keamanan belum bisa dipastikan.',
    }
  }
  const priorityCollector = health?.collectors?.find(
    (collector) => collector.collector_id === overview?.priority_incident?.collector_id,
  )
  if (overview?.priority_incident && ['critical', 'elevated', 'monitoring'].includes(status) && priorityCollector?.online !== true) {
    return {
      label: 'INSIDEN PERLU VERIFIKASI', tone: 'warning',
      description: 'Insiden prioritas terakhir tercatat aktif, tetapi status collectornya belum terkonfirmasi. Tinjau catatan insiden dan koneksi collector.',
    }
  }
  if (status === 'critical') return {
    label: 'INSIDEN KRITIS AKTIF', tone: 'alert',
    description: 'Ada insiden kritis aktif yang belum ditangani. Respons segera diperlukan.',
  }
  if (status === 'elevated') return {
    label: 'INSIDEN AKTIF', tone: 'alert',
    description: 'Ada insiden prioritas tinggi yang masih aktif dan belum ditangani.',
  }
  if (status === 'monitoring') return {
    label: 'WASPADA', tone: 'warning',
    description: 'Ada aktivitas terdeteksi yang perlu ditinjau.',
  }
  if (status === 'healthy') {
    if (health?.status === 'ok') return {
      label: 'NORMAL', tone: 'normal',
      description: 'Tidak ada ancaman aktif terdeteksi yang memerlukan penanganan.',
    }
    if (health?.status === 'degraded') return {
      label: 'PEMANTAUAN TERBATAS', tone: 'warning',
      description: 'Sebagian collector tidak berfungsi normal. Kondisi belum terpantau sepenuhnya.',
    }
  }
  if (loading && (!status || status === 'healthy')) return {
    label: 'MEMUAT', tone: 'neutral',
    description: 'Menunggu data keamanan terbaru dari collector.',
  }
  return unavailable
}

export function collectorStatus(collector) {
  if (collector.online === false) return { label: 'Offline', tone: 'neutral' }
  if (!collector.online || !collector.status || collector.status === 'unknown') return { label: 'Belum diketahui', tone: 'neutral' }
  if (collector.status === 'running') return { label: 'Aktif', tone: 'normal' }
  return { label: 'Perlu perhatian', tone: 'warning' }
}

export function incidentActivity(incident, collector, containment) {
  if (incident.status === 'resolved' || incident.status === 'false_positive') {
    return { label: 'Riwayat', tone: 'neutral' }
  }
  if (incident.detection_state === 'quiet') return { label: 'Tidak lagi teramati', tone: 'neutral' }
  if (incident.detection_state !== 'active') return { label: 'Belum diketahui', tone: 'neutral' }
  if (collector?.online !== true) return { label: 'Terakhir terdeteksi aktif', tone: 'neutral' }
  if (containment === 'contained') return { label: 'Terkendali', tone: 'normal' }
  if (containment === 'uncontained' && ['high', 'critical'].includes(incident.severity)) {
    return { label: 'Deteksi aktif · Belum tertangani', tone: 'alert' }
  }
  return { label: 'Deteksi aktif', tone: 'warning' }
}

export function resourceHealth(status, availability) {
  if (availability !== 'online') return { label: 'Belum diketahui', tone: 'neutral' }
  // Resource saturation is an operational warning, not an attack signal.
  if (status === 'healthy') return { label: 'Sehat', tone: 'normal' }
  if (status === 'degraded') return { label: 'Perlu perhatian', tone: 'warning' }
  if (status === 'critical') return { label: 'Resource kritis', tone: 'warning' }
  return { label: 'Belum diketahui', tone: 'neutral' }
}

export function iotReading(status) {
  const event = status.security_event
  const deviceTime = Date.parse(status.last_updated)
  const eventTime = Date.parse(event?.timestamp)
  const deviceActivity = ['NORMAL', 'ABNORMAL'].includes(status.activity) ? status.activity : 'UNKNOWN'
  // Opened/updated events can stay cached after the ESP8266 confirms recovery.
  const currentEvent = event?.activity === 'ABNORMAL' && Number.isFinite(eventTime) &&
    (eventTime > deviceTime || (deviceActivity === 'UNKNOWN' && !Number.isFinite(deviceTime)))
  if (currentEvent) return { activity: 'ABNORMAL', area: event.area, event }
  if (deviceActivity === 'ABNORMAL' && event?.activity === 'ABNORMAL' &&
      event.area === status.area && Number.isFinite(eventTime)) {
    return { activity: 'ABNORMAL', area: status.area, event }
  }
  // Do not report normal solely from a collector message if the board hasn't confirmed it.
  return { activity: deviceActivity, area: status.area, event: null }
}
