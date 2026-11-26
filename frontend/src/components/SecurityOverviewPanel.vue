<script setup>
import { computed, ref, watch } from 'vue'
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  CircleDot,
  Clock3,
  LoaderCircle,
  Radio,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from '@lucide/vue'
import { generateSecurityIncidentGuidance } from '../services/api'
import ThreatActivityChart from './ThreatActivityChart.vue'

const props = defineProps({
  overview: { type: Object, default: null },
  health: { type: Object, default: null },
  loading: Boolean,
  socketState: { type: String, default: 'disconnected' },
})

const emit = defineEmits(['quick-action'])

const statusMeta = computed(() => {
  const states = {
    healthy: {
      label: 'AMAN',
      tone: 'brand',
      description: 'Tidak ada ancaman aktif yang memerlukan penanganan.',
    },
    monitoring: {
      label: 'MONITORING',
      tone: 'amber',
      description: 'Aktivitas ancaman sedang dipantau dan perlu ditinjau.',
    },
    elevated: {
      label: 'WASPADA',
      tone: 'amber',
      description: 'Insiden prioritas tinggi menunggu penanganan administrator.',
    },
    critical: {
      label: 'KRITIS',
      tone: 'red',
      description: 'Ancaman kritis aktif memerlukan respons segera.',
    },
    offline: {
      label: 'OFFLINE',
      tone: 'zinc',
      description: 'Collector tidak mengirim telemetry terbaru.',
    },
  }
  return states[props.overview?.security_status] || {
    label: 'MEMUAT',
    tone: 'zinc',
    description: 'Menunggu kondisi keamanan terbaru dari collector.',
  }
})

const statusBadgeClass = computed(() => ({
  brand: 'border-brand-200 bg-brand-50 text-brand-700 dark:border-brand-600/30 dark:bg-brand-600/10 dark:text-brand-200',
  amber: 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300',
  red: 'border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/30 dark:text-red-300',
  zinc: 'border-line bg-canvas text-muted dark:border-[#83343e] dark:bg-[#51171d] dark:text-[#dfc7ca]',
}[statusMeta.value.tone]))

const summaryMetrics = computed(() => [
  {
    label: 'Belum Ditangani',
    value: props.overview?.uncontained_incidents ?? '—',
    delta: Number(props.overview?.uncontained_incidents) > 0
      ? `+${props.overview.uncontained_incidents} baru`
      : '',
    tone: Number(props.overview?.uncontained_incidents) > 0 ? 'amber' : 'neutral',
  },
  {
    label: 'Sudah Ditangani',
    value: props.overview?.contained_incidents ?? '—',
    delta: '',
    tone: 'brand',
  },
  {
    label: 'Ancaman Kritis',
    value: props.overview?.critical_threats ?? '—',
    delta: '',
    tone: Number(props.overview?.critical_threats) > 0 ? 'red' : 'neutral',
  },
])

const collectors = computed(() => props.health?.collectors || [])
const primaryCollector = computed(() => (
  collectors.value.find((collector) => collector.online) || collectors.value[0] || null
))
const secondaryCollectors = computed(() => collectors.value.filter(
  (collector) => collector.collector_id !== primaryCollector.value?.collector_id,
))
const collectorRunning = computed(() => (
  Boolean(primaryCollector.value?.online) && primaryCollector.value?.status === 'running'
))
const collectorStatusLabel = computed(() => {
  if (!primaryCollector.value) return 'Belum tersedia'
  if (!primaryCollector.value.online) return 'Offline'
  const value = String(primaryCollector.value.status || 'unknown')
  return value.charAt(0).toUpperCase() + value.slice(1)
})
const collectorLastActivity = computed(() => (
  primaryCollector.value?.last_event_at || primaryCollector.value?.last_heartbeat_at
))

const priorityIncident = computed(() => props.overview?.priority_incident || null)
const priorityIsMikrotik = computed(() => (
  String(priorityIncident.value?.incident_type || '').startsWith('mikrotik_')
  || String(priorityIncident.value?.collector_id || '').toLowerCase().includes('mikrotik')
))
const priorityTarget = computed(() => {
  const incident = priorityIncident.value
  if (!incident) return 'Infrastructure'
  return incident.target_service || (incident.destination_port
    ? `Port ${incident.destination_port}`
    : priorityIsMikrotik.value ? 'MikroTik router' : 'VPS host')
})
const priorityTypeLabel = computed(() => formatIncidentType(priorityIncident.value?.incident_type))
const priorityContainment = computed(() => props.overview?.priority_containment || {
  status: 'uncontained',
  method: null,
  observed_at: null,
  summary: 'Belum ada bukti containment otomatis.',
})
const incidentHandled = computed(() => priorityContainment.value.status === 'contained')
const additionalRelatedIncidents = computed(() => Math.max(
  0,
  Number(
    incidentHandled.value
      ? props.overview?.contained_incidents
      : props.overview?.uncontained_incidents,
  ) - 1,
))
const containmentMethodLabel = computed(() => ({
  fail2ban: 'Fail2ban',
  firewall: 'Firewall UFW',
  mikrotik_firewall: 'Firewall MikroTik',
}[priorityContainment.value.method] || 'Sistem keamanan'))

const quickActions = computed(() => [
  {
    id: 'incidents',
    label: 'Lihat Semua Insiden',
    description: 'Tinjau evidence dan status seluruh insiden.',
    icon: ShieldAlert,
  },
  {
    id: 'firewall',
    label: priorityIsMikrotik.value ? 'Cek IP di MikroTik' : 'Cek IP di Firewall',
    description: priorityIncident.value?.source_ip
      ? `Telusuri ${priorityIncident.value.source_ip} pada log ${priorityIsMikrotik.value ? 'RouterOS' : 'UFW'}.`
      : `Telusuri alamat sumber pada log ${priorityIsMikrotik.value ? 'RouterOS' : 'UFW'}.`,
    icon: Search,
  },
  {
    id: 'block-history',
    label: priorityIsMikrotik.value ? 'Riwayat Drop Router' : 'Riwayat Blokir',
    description: priorityIsMikrotik.value
      ? 'Tinjau koneksi yang ditolak firewall MikroTik.'
      : 'Tinjau event blokir yang dilaporkan Fail2ban.',
    icon: Clock3,
  },
])

const guidance = ref(null)
const guidanceLoading = ref(false)
const guidanceError = ref('')
let guidanceRequest = 0

const guidanceSignature = computed(() => {
  const incident = priorityIncident.value
  if (!incident || incidentHandled.value) return ''
  return String(incident.id)
})

async function loadGuidance() {
  const incident = priorityIncident.value
  if (!incident || incidentHandled.value || guidanceLoading.value) return
  const requestId = ++guidanceRequest
  guidanceLoading.value = true
  guidanceError.value = ''
  try {
    const response = await generateSecurityIncidentGuidance(incident.id)
    if (requestId === guidanceRequest && priorityIncident.value?.id === incident.id) {
      guidance.value = response
    }
  } catch (error) {
    if (requestId === guidanceRequest) {
      guidanceError.value = error.message || 'Panduan Hermes belum tersedia.'
    }
  } finally {
    if (requestId === guidanceRequest) guidanceLoading.value = false
  }
}

watch(
  guidanceSignature,
  (signature) => {
    guidanceRequest += 1
    guidance.value = null
    guidanceError.value = ''
    guidanceLoading.value = false
    if (signature) loadGuidance()
  },
  { immediate: true },
)

function parseDate(value) {
  if (!value) return null
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return Number.isNaN(date.getTime()) ? null : date
}

function formatTime(value) {
  const date = parseDate(value)
  if (!date) return 'Belum ada aktivitas'
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('id-ID', {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hourCycle: 'h23',
    }).formatToParts(date).map((part) => [part.type, part.value]),
  )
  return `${parts.day} ${String(parts.month || '').replace('.', '')}, ${parts.hour}:${parts.minute}:${parts.second}`
}

function formatSource(value) {
  return String(value || '').replaceAll('-', ' ')
}

function formatIncidentType(value) {
  const type = String(value || '').toLowerCase()
  const labels = {
    ssh_brute_force: 'SSH Brute Force',
    ssh_bruteforce: 'SSH Brute Force',
    ssh_preauth_failures: 'SSH Pre-auth Failures',
    ssh_pre_auth_failures: 'SSH Pre-auth Failures',
    suspicious_port_scan: 'Port Scan',
    port_scan: 'Port Scan',
    mikrotik_login_brute_force: 'MikroTik Login Brute Force',
    mikrotik_port_scan: 'MikroTik Port Scan',
    mikrotik_firewall_flood: 'MikroTik Firewall Flood',
    suspicious_authentication: 'Autentikasi Mencurigakan',
    sudo_auth_failure: 'Kegagalan Sudo',
    sensitive_web_path_scan: 'Pemindaian Path Web',
    firewall_configuration_change: 'Perubahan Firewall',
    abnormal_cpu_usage: 'Penggunaan CPU Abnormal',
    critical_service_failure: 'Kegagalan Layanan Kritis',
  }
  if (labels[type]) return labels[type]
  if (!type) return 'Tidak diketahui'
  return type
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ')
}

function severityClass(value) {
  return {
    critical: 'border-red-200 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/35 dark:text-red-300',
    high: 'border-orange-200 bg-orange-50 text-orange-700 dark:border-orange-900 dark:bg-orange-950/35 dark:text-orange-300',
    medium: 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/35 dark:text-amber-300',
    low: 'border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-900 dark:bg-blue-950/35 dark:text-blue-300',
    info: 'border-line bg-canvas text-muted dark:border-[#83343e] dark:bg-[#51171d] dark:text-[#dfc7ca]',
  }[value] || 'border-line bg-canvas text-muted dark:border-[#83343e] dark:bg-[#51171d] dark:text-[#dfc7ca]'
}

function openQuickAction(action) {
  emit('quick-action', {
    action,
    sourceIp: priorityIncident.value?.source_ip || '',
    incidentType: priorityIncident.value?.incident_type || '',
  })
}
</script>

<template>
  <div class="space-y-4 sm:space-y-5">
    <section class="grid gap-4 lg:grid-cols-2" aria-label="Security status and summary">
      <article class="min-w-0 rounded-2xl border border-line bg-white p-4 shadow-[0_1px_2px_rgba(52,20,25,0.04)] dark:border-[#6f2932] dark:bg-[#431218] sm:p-5">
        <div class="flex flex-wrap items-start justify-between gap-3">
          <div class="min-w-0">
            <p class="text-[10px] font-semibold uppercase tracking-[0.15em] text-muted dark:text-[#d8bfc2]">Current posture</p>
            <h3 class="mt-1 text-sm font-semibold tracking-[-0.01em] sm:text-[15px]">Security Status &amp; Telemetry Collector</h3>
          </div>
          <span class="inline-flex h-7 items-center rounded-full border px-2.5 text-[9px] font-bold tracking-[0.08em]" :class="statusBadgeClass">
            {{ statusMeta.label }}
          </span>
        </div>
        <p class="mt-2 text-[11px] leading-5 text-muted dark:text-[#d8bfc2]">{{ statusMeta.description }}</p>

        <div class="mt-4 border-t border-line pt-4 dark:border-[#6f2932]">
          <div v-if="primaryCollector" class="flex items-center gap-3">
            <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-brand-100 bg-brand-50 text-brand-700 dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-brand-200">
              <Radio :size="18" />
            </span>
            <div class="min-w-0 flex-1">
              <p class="text-[9px] font-semibold uppercase tracking-[0.13em] text-muted dark:text-[#d8bfc2]">Telemetry collector</p>
              <p class="mt-1 truncate font-mono text-xs font-semibold" :title="primaryCollector.collector_id">{{ primaryCollector.collector_id }}</p>
            </div>
            <span class="inline-flex shrink-0 items-center gap-1.5 text-[10px] font-semibold" :class="collectorRunning ? 'text-brand-700 dark:text-brand-200' : 'text-red-700 dark:text-red-300'">
              <span class="relative flex h-2 w-2">
                <span v-if="collectorRunning" class="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand-500 opacity-40" />
                <span class="relative inline-flex h-2 w-2 rounded-full" :class="collectorRunning ? 'bg-brand-600' : 'bg-red-500'" />
              </span>
              {{ collectorStatusLabel }}
            </span>
          </div>
          <div v-if="secondaryCollectors.length" class="mt-3 flex flex-wrap gap-2">
            <span
              v-for="collector in secondaryCollectors"
              :key="collector.collector_id"
              class="inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 font-mono text-[8px]"
              :class="collector.online && collector.status === 'running'
                ? 'border-brand-100 bg-brand-50 text-brand-700 dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-brand-200'
                : 'border-red-100 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300'"
            >
              <span class="h-1.5 w-1.5 rounded-full" :class="collector.online && collector.status === 'running' ? 'bg-brand-600' : 'bg-red-500'" />
              {{ collector.collector_id }}
            </span>
          </div>
          <div v-if="!primaryCollector" class="flex min-h-10 items-center gap-2 text-xs text-muted dark:text-[#d8bfc2]">
            <LoaderCircle v-if="loading" :size="16" class="animate-spin text-brand-600" />
            <CircleDot v-else :size="15" />
            {{ loading ? 'Memuat collector...' : 'Collector belum terdaftar' }}
          </div>

          <div class="mt-4 grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto] sm:items-end">
            <div>
              <p class="text-[9px] font-medium text-muted dark:text-[#d8bfc2]">Log sources</p>
              <div v-if="primaryCollector?.sources?.length" class="mt-2 flex flex-wrap gap-1.5">
                <span
                  v-for="source in primaryCollector.sources"
                  :key="source.id"
                  class="inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 font-mono text-[8px] font-medium"
                  :class="source.running
                    ? 'border-brand-100 bg-brand-50 text-brand-700 dark:border-brand-600/20 dark:bg-brand-600/10 dark:text-brand-200'
                    : 'border-red-100 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/25 dark:text-red-300'"
                  :title="source.id"
                >
                  <span class="h-1.5 w-1.5 rounded-full" :class="source.running ? 'bg-brand-600' : 'bg-red-500'" />
                  {{ formatSource(source.id) }}
                </span>
              </div>
              <p v-else class="mt-2 text-[10px] text-muted dark:text-[#d8bfc2]">Belum ada source yang dilaporkan.</p>
            </div>
            <div class="sm:text-right">
              <p class="text-[9px] font-medium text-muted dark:text-[#d8bfc2]">Last activity</p>
              <p class="mt-1 font-mono text-[10px] font-semibold">{{ formatTime(collectorLastActivity) }}</p>
              <p class="mt-1 inline-flex items-center gap-1 text-[8px] text-muted dark:text-[#b69da1]">
                <CircleDot :size="9" /> {{ socketState === 'connected' ? 'Live feed' : 'REST fallback' }}
              </p>
            </div>
          </div>
        </div>
      </article>

      <article class="min-w-0 rounded-2xl border border-line bg-white p-4 shadow-[0_1px_2px_rgba(52,20,25,0.04)] dark:border-[#6f2932] dark:bg-[#431218] sm:p-5">
        <div>
          <p class="text-[10px] font-semibold uppercase tracking-[0.15em] text-muted dark:text-[#d8bfc2]">Summary metrics</p>
          <h3 class="mt-1 text-sm font-semibold tracking-[-0.01em] sm:text-[15px]">Ringkasan Insiden</h3>
          <p class="mt-1 text-[11px] text-muted dark:text-[#d8bfc2]">Kondisi insiden aktif berdasarkan bukti containment.</p>
        </div>

        <dl class="mt-5 grid divide-y divide-line overflow-hidden rounded-xl border border-line dark:divide-[#6f2932] dark:border-[#6f2932] sm:grid-cols-3 sm:divide-x sm:divide-y-0">
          <div v-for="metric in summaryMetrics" :key="metric.label" class="min-w-0 px-4 py-4 sm:px-3 sm:py-5">
            <div class="flex items-center gap-2">
              <span
                class="h-2 w-2 shrink-0 rounded-full"
                :class="{
                  'bg-amber-500': metric.tone === 'amber',
                  'bg-brand-600': metric.tone === 'brand',
                  'bg-red-500': metric.tone === 'red',
                  'bg-[#c2afb2] dark:bg-[#9e8589]': metric.tone === 'neutral',
                }"
              />
              <dt class="truncate text-[9px] font-semibold uppercase tracking-[0.08em] text-muted dark:text-[#d8bfc2]">{{ metric.label }}</dt>
            </div>
            <dd class="mt-3 flex flex-wrap items-end gap-2">
              <span class="text-[30px] font-semibold leading-none tracking-[-0.045em]" :class="metric.tone === 'red' ? 'text-red-700 dark:text-red-300' : ''">{{ metric.value }}</span>
              <span v-if="metric.delta" class="mb-0.5 rounded-full bg-amber-50 px-2 py-1 text-[8px] font-bold text-amber-700 dark:bg-amber-950/30 dark:text-amber-300">{{ metric.delta }}</span>
            </dd>
          </div>
        </dl>
      </article>
    </section>

    <section class="min-w-0 overflow-hidden rounded-2xl border border-line bg-white shadow-[0_1px_2px_rgba(52,20,25,0.04)] dark:border-[#6f2932] dark:bg-[#431218]" aria-labelledby="active-incident-title">
      <template v-if="priorityIncident">
        <header class="border-b border-line px-4 py-4 dark:border-[#6f2932] sm:px-5">
          <div class="flex flex-wrap items-center gap-2">
            <span
              class="inline-flex h-7 items-center rounded-full border px-2.5 text-[9px] font-bold uppercase tracking-[0.08em]"
              :class="incidentHandled
                ? 'border-brand-200 bg-brand-50 text-brand-700 dark:border-brand-600/30 dark:bg-brand-600/10 dark:text-brand-200'
                : 'border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-300'"
            >
              {{ incidentHandled ? 'Sudah Ditangani' : 'Belum Ditangani' }}
            </span>
            <span class="inline-flex h-7 items-center rounded-full border px-2.5 text-[9px] font-bold uppercase tracking-[0.08em]" :class="severityClass(priorityIncident.severity)">
              {{ priorityIncident.severity }}
            </span>
            <span v-if="additionalRelatedIncidents" class="text-[9px] font-medium text-muted dark:text-[#d8bfc2]">+{{ additionalRelatedIncidents }} insiden terkait</span>
          </div>
          <h3 id="active-incident-title" class="mt-3 text-lg font-semibold leading-6 tracking-[-0.025em] sm:text-xl">{{ priorityIncident.title }}</h3>
        </header>

        <div class="p-4 sm:p-5">
          <dl class="grid gap-4 min-[440px]:grid-cols-2 lg:grid-cols-4">
            <div class="min-w-0 border-l-2 border-line pl-3 dark:border-[#83343e]">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-muted dark:text-[#d8bfc2]">Jenis Serangan</dt>
              <dd class="mt-2 text-xs font-semibold leading-5">{{ priorityTypeLabel }}</dd>
            </div>
            <div class="min-w-0 border-l-2 border-amber-300 pl-3 dark:border-amber-800">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-muted dark:text-[#d8bfc2]">IP Sumber</dt>
              <dd class="mt-1.5 truncate font-mono text-base font-semibold tracking-[-0.02em]" :title="priorityIncident.source_ip || 'Local host'">{{ priorityIncident.source_ip || 'Local host' }}</dd>
            </div>
            <div class="min-w-0 border-l-2 border-line pl-3 dark:border-[#83343e]">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-muted dark:text-[#d8bfc2]">Target</dt>
              <dd class="mt-2 truncate text-xs font-semibold" :title="priorityTarget">{{ priorityTarget }}</dd>
              <p v-if="priorityIncident.destination_port" class="mt-1 font-mono text-[9px] text-muted dark:text-[#d8bfc2]">port {{ priorityIncident.destination_port }}</p>
            </div>
            <div class="min-w-0 border-l-2 border-line pl-3 dark:border-[#83343e]">
              <dt class="text-[9px] font-semibold uppercase tracking-[0.11em] text-muted dark:text-[#d8bfc2]">Frekuensi</dt>
              <dd class="mt-2 text-xs font-semibold">{{ priorityIncident.occurrences }} kejadian</dd>
            </div>
          </dl>

          <div class="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4 dark:border-[#6f2932]">
            <p class="inline-flex items-center gap-2 text-[10px] text-muted dark:text-[#d8bfc2]">
              <Clock3 :size="13" /> Last detected:
              <time class="font-mono font-semibold text-copy dark:text-[#fff7f7]" :datetime="priorityIncident.last_detected">{{ formatTime(priorityIncident.last_detected) }}</time>
            </p>
          </div>

          <div v-if="incidentHandled" class="mt-4 flex items-start gap-3 rounded-xl border border-brand-200 bg-brand-50 px-3.5 py-3 text-brand-800 dark:border-brand-600/30 dark:bg-brand-600/10 dark:text-[#f9dfe2]" role="status">
            <CheckCircle2 :size="16" class="mt-0.5 shrink-0" />
            <div>
              <p class="text-[10px] font-semibold">Containment terverifikasi melalui {{ containmentMethodLabel }}</p>
              <p class="mt-1 text-[9px] leading-4 opacity-80">{{ priorityContainment.summary }}</p>
              <p v-if="priorityContainment.observed_at" class="mt-1.5 font-mono text-[8px] opacity-70">Bukti tindakan: {{ formatTime(priorityContainment.observed_at) }}</p>
            </div>
          </div>
          <div v-else class="mt-4 flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 px-3.5 py-3 text-amber-950 dark:border-amber-900 dark:bg-amber-950/25 dark:text-amber-100" role="alert">
            <AlertTriangle :size="16" class="mt-0.5 shrink-0 text-amber-700 dark:text-amber-300" />
            <div>
              <p class="text-[10px] font-semibold">Belum ada bukti serangan telah ditangani</p>
              <p class="mt-1 text-[9px] leading-4 text-amber-900/75 dark:text-amber-100/75">{{ priorityContainment.summary }} Hermes menyiapkan rekomendasi di bawah.</p>
            </div>
          </div>
        </div>
      </template>

      <div v-else-if="loading" class="flex min-h-40 items-center justify-center gap-2 px-5 text-xs text-muted dark:text-[#d8bfc2]">
        <LoaderCircle :size="18" class="animate-spin text-brand-600" /> Memuat insiden prioritas...
      </div>
      <div v-else class="flex min-h-40 items-center gap-4 px-5 py-8">
        <span class="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-brand-200"><ShieldCheck :size="21" /></span>
        <div>
          <p class="text-sm font-semibold">Tidak ada insiden aktif prioritas tinggi</p>
          <p class="mt-1 text-[10px] leading-5 text-muted dark:text-[#d8bfc2]">Collector tetap memantau sumber log dan akan menampilkan insiden terpenting di sini.</p>
        </div>
      </div>
    </section>

    <section class="min-w-0 overflow-hidden rounded-2xl border border-line bg-white shadow-[0_1px_2px_rgba(52,20,25,0.04)] dark:border-[#6f2932] dark:bg-[#431218]" aria-labelledby="hermes-guidance-title">
      <header class="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-4 dark:border-[#6f2932] sm:px-5">
        <div class="flex items-center gap-3">
          <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-700 dark:bg-brand-600/10 dark:text-brand-200"><Sparkles :size="18" /></span>
          <div>
            <p class="text-[9px] font-bold uppercase tracking-[0.16em] text-brand-700 dark:text-accent-300">Hermes</p>
            <h3 id="hermes-guidance-title" class="mt-0.5 text-sm font-semibold tracking-[0.04em]">SECURITY ADVISORY</h3>
            <p class="mt-0.5 text-[9px] text-muted dark:text-[#d8bfc2]">Panduan penanganan serangan</p>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <span v-if="priorityIncident && !incidentHandled" class="rounded-full border px-2.5 py-1 text-[8px] font-bold uppercase tracking-[0.08em]" :class="severityClass(priorityIncident.severity)">Risk {{ priorityIncident.severity }}</span>
          <span v-if="guidance" class="max-w-56 truncate rounded-lg bg-brand-50 px-2.5 py-1.5 font-mono text-[8px] font-semibold text-brand-700 dark:bg-brand-600/10 dark:text-brand-200" :title="`${guidance.provider} · ${guidance.model}`">{{ guidance.provider }} · {{ guidance.model }}</span>
          <button
            v-else-if="guidanceError"
            type="button"
            :disabled="guidanceLoading"
            class="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line px-2.5 text-[9px] font-semibold text-muted transition hover:border-brand-200 hover:bg-brand-50 hover:text-brand-700 focus:outline-none focus:ring-2 focus:ring-brand-600/25 disabled:opacity-50 dark:border-[#83343e] dark:text-[#dfc7ca]"
            @click="loadGuidance"
          >
            <RefreshCw :size="12" :class="guidanceLoading ? 'animate-spin' : ''" /> Coba lagi
          </button>
        </div>
      </header>

      <div class="p-4 sm:p-5">
        <template v-if="priorityIncident && !incidentHandled">
          <div v-if="guidanceLoading" class="flex min-h-32 items-center justify-center gap-2 rounded-xl border border-line bg-canvas/60 px-4 text-xs text-muted dark:border-[#6f2932] dark:bg-[#51171d] dark:text-[#d8bfc2]" aria-live="polite">
            <LoaderCircle :size="17" class="animate-spin text-brand-600" /> Hermes sedang menyusun langkah aman...
          </div>

          <div v-else-if="guidanceError" class="rounded-xl border border-amber-200 bg-amber-50 p-4 text-amber-950 dark:border-amber-900 dark:bg-amber-950/20 dark:text-amber-100" role="status">
            <p class="text-[11px] font-semibold">Panduan Hermes belum tersedia</p>
            <p class="mt-1 text-[10px] leading-5 opacity-75">{{ guidanceError }}</p>
            <div class="mt-3 border-t border-amber-200/70 pt-3 dark:border-amber-900/70">
              <p class="text-[9px] font-semibold uppercase tracking-[0.12em]">Rekomendasi detector</p>
              <p class="mt-1.5 text-[10px] leading-5">{{ priorityIncident.recommended_action }}</p>
            </div>
          </div>

          <template v-else-if="guidance">
            <div class="rounded-xl border border-line bg-canvas/60 p-4 dark:border-[#6f2932] dark:bg-[#51171d]">
              <p class="text-[9px] font-semibold uppercase tracking-[0.13em] text-brand-700 dark:text-accent-300">Analisis Hermes</p>
              <p class="mt-2 text-[11px] leading-5 text-[#70575b] dark:text-[#f0dde0]">{{ guidance.summary }}</p>
            </div>

            <div class="mt-4">
              <p class="text-[9px] font-semibold uppercase tracking-[0.13em] text-muted dark:text-[#d8bfc2]">Langkah mitigasi</p>
              <ol class="mt-2 grid gap-2 lg:grid-cols-2">
                <li v-for="(action, index) in guidance.actions" :key="`${index}-${action}`" class="flex min-w-0 gap-3 rounded-xl border border-line p-3.5 dark:border-[#83343e]">
                  <span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-brand-100 text-[9px] font-bold text-brand-700 dark:bg-brand-600/15 dark:text-brand-200">{{ index + 1 }}</span>
                  <p class="min-w-0 break-words text-[10px] leading-5">{{ action }}</p>
                </li>
              </ol>
            </div>

            <div v-if="guidance.verification.length || guidance.cautions.length" class="mt-4 grid gap-3 lg:grid-cols-2">
              <div v-if="guidance.verification.length" class="rounded-xl border border-brand-100 bg-brand-50/60 p-4 dark:border-brand-600/20 dark:bg-brand-600/10">
                <p class="text-[9px] font-semibold uppercase tracking-[0.12em] text-brand-700 dark:text-brand-200">Verifikasi setelah tindakan</p>
                <ul class="mt-2.5 space-y-2 text-[10px] leading-4">
                  <li v-for="item in guidance.verification" :key="item" class="flex gap-2"><ShieldCheck :size="13" class="mt-0.5 shrink-0 text-brand-600" /><span>{{ item }}</span></li>
                </ul>
              </div>
              <div v-if="guidance.cautions.length" class="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-amber-950 dark:border-amber-900 dark:bg-amber-950/20 dark:text-amber-100">
                <p class="text-[9px] font-semibold uppercase tracking-[0.12em]">Perhatian operasional</p>
                <ul class="mt-2.5 space-y-2 text-[10px] leading-4 opacity-80"><li v-for="item in guidance.cautions" :key="item" class="flex gap-2"><AlertTriangle :size="12" class="mt-0.5 shrink-0" /><span>{{ item }}</span></li></ul>
              </div>
            </div>
          </template>
        </template>

        <div v-else-if="incidentHandled" class="flex min-h-28 items-center gap-3 rounded-xl border border-brand-100 bg-brand-50/60 p-4 dark:border-brand-600/20 dark:bg-brand-600/10">
          <CheckCircle2 :size="19" class="shrink-0 text-brand-700 dark:text-brand-200" />
          <div><p class="text-xs font-semibold">Panduan AI tidak diperlukan</p><p class="mt-1 text-[9px] leading-4 text-muted dark:text-[#d8bfc2]">Bukti containment untuk insiden prioritas telah terverifikasi.</p></div>
        </div>
        <div v-else class="flex min-h-28 items-center gap-3 rounded-xl border border-dashed border-line bg-canvas/50 p-4 dark:border-[#83343e] dark:bg-[#51171d]">
          <Sparkles :size="18" class="shrink-0 text-brand-600" />
          <div><p class="text-xs font-semibold">Menunggu insiden yang memerlukan advisory</p><p class="mt-1 text-[9px] leading-4 text-muted dark:text-[#d8bfc2]">Hermes akan menyusun panduan saat ada insiden aktif yang belum ditangani.</p></div>
        </div>
      </div>

      <footer class="border-t border-line bg-canvas/60 px-4 py-3 dark:border-[#6f2932] dark:bg-[#51171d] sm:px-5">
        <p class="text-[8px] leading-4 text-muted dark:text-[#b69da1]">Saran AI bersifat advisory. Verifikasi bukti, siapkan rollback, dan minta persetujuan administrator sebelum mengubah layanan atau firewall.</p>
      </footer>
    </section>

    <section class="grid items-stretch gap-4 lg:grid-cols-[minmax(0,1.85fr)_minmax(280px,1fr)]" aria-label="Activity and quick actions">
      <ThreatActivityChart :points="overview?.trend || []" :loading="loading && !overview" />

      <article class="min-w-0 rounded-2xl border border-line bg-white p-4 shadow-[0_1px_2px_rgba(52,20,25,0.04)] dark:border-[#6f2932] dark:bg-[#431218] sm:p-5">
        <div>
          <p class="text-[10px] font-semibold uppercase tracking-[0.14em] text-brand-700 dark:text-accent-300">Quick actions</p>
          <h3 class="mt-1 text-sm font-semibold">Navigasi keamanan</h3>
          <p class="mt-1 text-[9px] leading-4 text-muted dark:text-[#d8bfc2]">Buka evidence dan aktivitas terkait tanpa mengubah konfigurasi VPS atau router.</p>
        </div>

        <nav class="mt-4 space-y-2" aria-label="Security quick actions">
          <button
            v-for="action in quickActions"
            :key="action.id"
            type="button"
            class="group flex min-h-14 w-full items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-left transition duration-150 hover:border-brand-200 hover:bg-brand-50/70 focus:outline-none focus:ring-2 focus:ring-brand-600/25 dark:border-[#83343e] dark:hover:border-brand-600/30 dark:hover:bg-brand-600/10"
            @click="openQuickAction(action.id)"
          >
            <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-canvas text-muted transition group-hover:bg-white group-hover:text-brand-700 dark:bg-[#51171d] dark:text-[#d8bfc2] dark:group-hover:bg-[#431218] dark:group-hover:text-[#f8c7cc]"><component :is="action.icon" :size="15" /></span>
            <span class="min-w-0 flex-1">
              <span class="block text-[10px] font-semibold">{{ action.label }}</span>
              <span class="mt-0.5 block text-[8px] leading-4 text-muted dark:text-[#d8bfc2]">{{ action.description }}</span>
            </span>
            <ArrowRight :size="14" class="shrink-0 text-muted transition group-hover:translate-x-0.5 group-hover:text-brand-700 dark:text-[#9c888c]" />
          </button>
        </nav>
      </article>
    </section>
  </div>
</template>
